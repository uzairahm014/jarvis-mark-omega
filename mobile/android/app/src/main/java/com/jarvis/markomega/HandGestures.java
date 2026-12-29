package com.jarvis.markomega;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.ImageFormat;
import android.graphics.Matrix;
import android.graphics.Rect;
import android.graphics.YuvImage;
import android.hardware.Camera;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.view.SurfaceView;

import com.google.mediapipe.framework.image.BitmapImageBuilder;
import com.google.mediapipe.framework.image.MPImage;
import com.google.mediapipe.tasks.components.containers.NormalizedLandmark;
import com.google.mediapipe.tasks.core.BaseOptions;
import com.google.mediapipe.tasks.vision.core.RunningMode;
import com.google.mediapipe.tasks.vision.handlandmarker.HandLandmarker;
import com.google.mediapipe.tasks.vision.handlandmarker.HandLandmarker.HandLandmarkerOptions;
import com.google.mediapipe.tasks.vision.handlandmarker.HandLandmarkerResult;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.util.List;

/**
 * Front-camera hand tracking with MediaPipe Hand Landmarker on the phone.
 * Emits {"type":"gesture","name":...} and {"type":"hand","x":..,"y":..} events.
 * Gestures: open_palm, fist, pinch, point, thumb_up, thumb_down, swipe_left, swipe_right.
 */
public class HandGestures {
    public interface Listener {
        void onEvent(JSONObject event);
    }

    private final SurfaceView surface;
    private final Listener listener;
    private HandlerThread thread;
    private Handler handler;
    private Camera camera;
    private HandLandmarker landmarker;
    private volatile boolean running = false;
    private int pw = 640, ph = 480;
    private long lastDetect = 0, lastGestureAt = 0, lastHandAt = 0;
    private String lastGesture = "";
    private float swipeStartX = -1f;
    private long swipeAt = 0;
    private boolean handVisible = false;

    public HandGestures(SurfaceView surface, Listener listener) {
        this.surface = surface;
        this.listener = listener;
    }

    public synchronized boolean start() {
        if (running) return true;
        try {
            BaseOptions base = BaseOptions.builder().setModelAssetPath("hand_landmarker.task").build();
            HandLandmarkerOptions options = HandLandmarkerOptions.builder()
                    .setBaseOptions(base)
                    .setRunningMode(RunningMode.IMAGE)
                    .setNumHands(1)
                    .setMinHandDetectionConfidence(0.5f)
                    .setMinHandPresenceConfidence(0.5f)
                    .setMinTrackingConfidence(0.5f)
                    .build();
            landmarker = HandLandmarker.createFromOptions(surface.getContext(), options);
        } catch (Throwable t) {
            emitError("Hand tracking could not start: " + t.getMessage());
            return false;
        }
        thread = new HandlerThread("jarvis-hands");
        thread.start();
        handler = new Handler(thread.getLooper());
        running = true;
        handler.post(this::openCamera);
        return true;
    }

    public synchronized void stop() {
        running = false;
        final HandlerThread t = thread;
        if (handler != null) handler.post(this::closeAll);
        if (t != null) t.quitSafely();
        handler = null;
        thread = null;
        handVisible = false;
        lastGesture = "";
        swipeStartX = -1f;
    }

    private void closeAll() {
        if (camera != null) {
            try {
                camera.setPreviewCallback(null);
                camera.stopPreview();
                camera.release();
            } catch (Throwable ignored) {
            }
            camera = null;
        }
        if (landmarker != null) {
            try {
                landmarker.close();
            } catch (Throwable ignored) {
            }
            landmarker = null;
        }
    }

    private void openCamera() {
        if (!running) return;
        try {
            int idx = -1;
            int n = Camera.getNumberOfCameras();
            Camera.CameraInfo info = new Camera.CameraInfo();
            for (int i = 0; i < n; i++) {
                Camera.getCameraInfo(i, info);
                if (info.facing == Camera.CameraInfo.CAMERA_FACING_FRONT) {
                    idx = i;
                    break;
                }
            }
            if (idx < 0 && n > 0) idx = 0;
            if (idx < 0) {
                emitError("This phone has no camera.");
                return;
            }
            if (!surface.getHolder().getSurface().isValid()) {
                if (running && handler != null) handler.postDelayed(this::openCamera, 300);
                return;
            }
            Camera cam = Camera.open(idx);
            Camera.Parameters p = cam.getParameters();
            List<Camera.Size> sizes = p.getSupportedPreviewSizes();
            Camera.Size best = null;
            for (Camera.Size s : sizes) {
                if (s.width <= 640 && (best == null || Math.abs(s.width - 640) < Math.abs(best.width - 640))) best = s;
            }
            if (best == null) best = sizes.get(0);
            pw = best.width;
            ph = best.height;
            p.setPreviewSize(pw, ph);
            p.setPreviewFormat(ImageFormat.NV21);
            cam.setParameters(p);
            cam.setDisplayOrientation(90);
            cam.setPreviewDisplay(surface.getHolder());
            cam.setPreviewCallback(this::onFrame);
            cam.startPreview();
            camera = cam;
        } catch (Throwable t) {
            emitError("Camera could not start: " + t.getMessage());
            closeAll();
        }
    }

    private void onFrame(byte[] data, Camera cam) {
        long now = SystemClock.elapsedRealtime();
        if (!running || landmarker == null) return;
        if (now - lastDetect < 110) return;      // about 9 frames per second is enough for gestures
        lastDetect = now;
        Bitmap raw = null;
        Bitmap upright = null;
        try {
            YuvImage yuv = new YuvImage(data, ImageFormat.NV21, pw, ph, null);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            yuv.compressToJpeg(new Rect(0, 0, pw, ph), 55, out);
            byte[] jpeg = out.toByteArray();
            raw = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.length);
            if (raw == null) return;
            // Turn the landscape sensor frame upright and mirror it, so the hand moves the same
            // way on screen as it does in front of the user.
            Matrix m = new Matrix();
            m.postRotate(90);
            m.postScale(-1f, 1f);
            upright = Bitmap.createBitmap(raw, 0, 0, raw.getWidth(), raw.getHeight(), m, true);
            MPImage img = new BitmapImageBuilder(upright).build();
            HandLandmarkerResult res = landmarker.detect(img);
            analyze(res, now);
        } catch (Throwable ignored) {
            // a dropped frame is fine
        } finally {
            if (upright != null && !upright.isRecycled()) upright.recycle();
            if (raw != null && !raw.isRecycled()) raw.recycle();
        }
    }

    private static float dist(NormalizedLandmark a, NormalizedLandmark b) {
        return (float) Math.hypot(a.x() - b.x(), a.y() - b.y());
    }

    private void analyze(HandLandmarkerResult res, long now) {
        List<List<NormalizedLandmark>> hands = null;
        try {
            hands = res.landmarks();
        } catch (Throwable ignored) {
        }
        if (hands == null || hands.isEmpty() || hands.get(0) == null || hands.get(0).size() < 21) {
            if (handVisible && now - lastHandAt > 200) {
                handVisible = false;
                lastGesture = "";
                swipeStartX = -1f;
                try {
                    JSONObject o = new JSONObject();
                    o.put("type", "hand");
                    listener.onEvent(o);
                } catch (Throwable ignored) {
                }
            }
            return;
        }
        List<NormalizedLandmark> L = hands.get(0);
        NormalizedLandmark wrist = L.get(0), thumbTip = L.get(4), indexMcp = L.get(5), indexPip = L.get(6), indexTip = L.get(8);
        NormalizedLandmark middleMcp = L.get(9), middlePip = L.get(10), middleTip = L.get(12);
        NormalizedLandmark ringPip = L.get(14), ringTip = L.get(16), pinkyMcp = L.get(17), pinkyPip = L.get(18), pinkyTip = L.get(20);
        float palm = Math.max(0.03f, dist(wrist, middleMcp));

        boolean idx = dist(indexTip, wrist) > dist(indexPip, wrist) * 1.12f;
        boolean mid = dist(middleTip, wrist) > dist(middlePip, wrist) * 1.12f;
        boolean rng = dist(ringTip, wrist) > dist(ringPip, wrist) * 1.12f;
        boolean pnk = dist(pinkyTip, wrist) > dist(pinkyPip, wrist) * 1.12f;
        int count = (idx ? 1 : 0) + (mid ? 1 : 0) + (rng ? 1 : 0) + (pnk ? 1 : 0);
        boolean thumbOut = dist(thumbTip, indexMcp) > palm * 0.95f;
        boolean pinch = dist(thumbTip, indexTip) < palm * 0.34f && dist(indexTip, indexMcp) > palm * 0.85f;

        String gesture = "";
        if (count == 0) {
            if (thumbOut && dist(thumbTip, L.get(2)) > palm * 0.9f) {
                gesture = thumbTip.y() < L.get(2).y() ? "thumb_up" : "thumb_down";
            } else {
                gesture = "fist";
            }
        } else if (pinch) {
            gesture = "pinch";
        } else if (count >= 4) {
            gesture = "open_palm";
        } else if (idx && !mid && !rng && !pnk) {
            gesture = "point";
        }

        // hand position for steering the hologram (mirrored view: x grows to the user's right)
        float hx = (indexMcp.x() + pinkyMcp.x()) * 0.5f;
        float hy = (wrist.y() + middleMcp.y()) * 0.5f;
        handVisible = true;
        if (now - lastHandAt > 100) {
            lastHandAt = now;
            try {
                JSONObject o = new JSONObject();
                o.put("type", "hand");
                o.put("x", Math.max(0f, Math.min(1f, hx)));
                o.put("y", Math.max(0f, Math.min(1f, hy)));
                listener.onEvent(o);
            } catch (Throwable ignored) {
            }
        }

        // side swipe with an open palm
        if ("open_palm".equals(gesture)) {
            if (swipeStartX < 0) {
                swipeStartX = hx;
                swipeAt = now;
            } else if (now - swipeAt > 70) {
                float dx = hx - swipeStartX;
                if (Math.abs(dx) > 0.20f && now - swipeAt < 520 && now - lastGestureAt > 500) {
                    lastGestureAt = now;
                    lastGesture = "";
                    swipeStartX = -1f;
                    emitGesture(dx > 0 ? "swipe_right" : "swipe_left");
                    return;
                }
                if (now - swipeAt > 450) {
                    swipeStartX = hx;
                    swipeAt = now;
                }
            }
        } else {
            swipeStartX = -1f;
        }

        if (!gesture.isEmpty()) {
            boolean changed = !gesture.equals(lastGesture);
            if (changed || now - lastGestureAt > 1400) {
                lastGesture = gesture;
                lastGestureAt = now;
                emitGesture(gesture);
            }
        }
    }

    private void emitGesture(String name) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "gesture");
            o.put("name", name);
            listener.onEvent(o);
        } catch (Throwable ignored) {
        }
    }

    private void emitError(String message) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "gestureError");
            o.put("error", message == null ? "unknown error" : message);
            listener.onEvent(o);
        } catch (Throwable ignored) {
        }
    }
}
