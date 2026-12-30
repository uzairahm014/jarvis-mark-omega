package com.jarvis.markomega;

import android.accessibilityservice.AccessibilityService;
import android.graphics.Rect;
import android.os.Bundle;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Lets JARVIS use other apps on this phone: read the screen, tap, type, scroll, go back or home.
 * It works only after the user turns it on in Android's Accessibility settings, it acts only on a
 * command, and it never reads or fills password fields.
 */
public class ControlService extends AccessibilityService {
    static volatile ControlService active;

    @Override protected void onServiceConnected() { active = this; }
    @Override public void onAccessibilityEvent(AccessibilityEvent event) { }
    @Override public void onInterrupt() { }

    @Override
    public void onDestroy() {
        if (active == this) active = null;
        super.onDestroy();
    }

    private void walk(AccessibilityNodeInfo n, List<AccessibilityNodeInfo> out) {
        if (n == null || out.size() > 600) return;
        if (n.isVisibleToUser() && !n.isPassword()) out.add(n);
        for (int i = 0; i < n.getChildCount(); i++) walk(n.getChild(i), out);
    }

    private List<AccessibilityNodeInfo> nodes() {
        List<AccessibilityNodeInfo> out = new ArrayList<>();
        walk(getRootInActiveWindow(), out);
        return out;
    }

    private static String label(AccessibilityNodeInfo n) {
        CharSequence t = n.getText() != null && n.getText().length() > 0 ? n.getText() : n.getContentDescription();
        return t == null ? "" : t.toString().replaceAll("\\s+", " ").trim();
    }

    private static AccessibilityNodeInfo clickable(AccessibilityNodeInfo n) {
        for (int up = 0; n != null && up < 6; up++, n = n.getParent()) if (n.isClickable() && n.isEnabled()) return n;
        return null;
    }

    String read() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return "The screen is not readable right now.";
        Set<String> lines = new LinkedHashSet<>();
        for (AccessibilityNodeInfo n : nodes()) {
            String t = label(n);
            if (n.isEditable()) lines.add("[field] " + t);
            else if (!t.isEmpty()) lines.add((clickable(n) != null ? "[button] " : "") + (t.length() > 120 ? t.substring(0, 120) : t));
        }
        StringBuilder sb = new StringBuilder("App: " + root.getPackageName());
        for (String l : lines) {
            if (sb.length() > 3000) break;
            sb.append('\n').append(l);
        }
        return sb.toString();
    }

    String act(String action, String text) throws Exception {
        switch (action) {
            case "back": performGlobalAction(GLOBAL_ACTION_BACK); return "Went back.";
            case "home": performGlobalAction(GLOBAL_ACTION_HOME); return "Went to the home screen.";
            case "tap": {
                String want = text.toLowerCase(Locale.ROOT).trim();
                if (want.isEmpty()) throw new Exception("Say which button to tap.");
                AccessibilityNodeInfo best = null;
                int score = 0;
                for (AccessibilityNodeInfo n : nodes()) {
                    String t = label(n).toLowerCase(Locale.ROOT);
                    int s = t.equals(want) ? 3 : t.startsWith(want) ? 2 : t.contains(want) ? 1 : 0;
                    if (s > score && clickable(n) != null) {
                        score = s;
                        best = n;
                    }
                }
                if (best == null) throw new Exception("I cannot see \"" + text + "\" on the screen.");
                String name = label(best);
                if (!clickable(best).performAction(AccessibilityNodeInfo.ACTION_CLICK)) throw new Exception("The tap on " + name + " did not work.");
                Thread.sleep(900);
                return "Tapped " + name + ". Now showing:\n" + read();
            }
            case "type": {
                AccessibilityNodeInfo field = findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
                if (field == null || !field.isEditable()) {
                    field = null;
                    for (AccessibilityNodeInfo n : nodes()) if (n.isEditable()) { field = n; break; }
                }
                if (field == null) throw new Exception("There is no text field on the screen.");
                if (field.isPassword()) throw new Exception("That is a password field. Please type it yourself, sir.");
                Bundle b = new Bundle();
                b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
                if (!field.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, b)) throw new Exception("That field did not accept text.");
                return "Typed it.";
            }
            case "scroll_down":
            case "scroll_up": {
                AccessibilityNodeInfo best = null;
                int area = 0;
                for (AccessibilityNodeInfo n : nodes()) {
                    if (!n.isScrollable()) continue;
                    Rect r = new Rect();
                    n.getBoundsInScreen(r);
                    if (r.width() * r.height() > area) {
                        area = r.width() * r.height();
                        best = n;
                    }
                }
                if (best == null) throw new Exception("Nothing here scrolls.");
                best.performAction(action.equals("scroll_down") ? AccessibilityNodeInfo.ACTION_SCROLL_FORWARD : AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD);
                Thread.sleep(600);
                return read();
            }
            default: throw new Exception("Unknown screen action " + action + ".");
        }
    }
}
