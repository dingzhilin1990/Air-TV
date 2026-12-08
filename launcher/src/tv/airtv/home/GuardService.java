package tv.airtv.home;

import android.accessibilityservice.AccessibilityService;
import android.content.Intent;
import android.view.accessibility.AccessibilityEvent;

import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

/**
 * Guard：不依赖"默认桌面"，靠无障碍把前台抢回来。
 * 适用场景：固件不认第三方 HOME 声明（小米 PatchWall、TCL、乐视等）。
 * 只在系统桌面重新出现时动作，其它应用不打扰。
 */
public class GuardService extends AccessibilityService {

    private static final Set<String> OEM_HOME = new HashSet<>(Arrays.asList(
            "com.mitv.tvhome",                          // 小米 PatchWall
            "com.stv.deskplatform",                     // 乐视
            "com.google.android.tvlauncher",            // Android TV 原生
            "com.google.android.apps.tv.launcherx",     // Google TV
            "com.tcl.tvlauncher",                       // TCL
            "com.cvte.tv.launcher",                     // CVTE 板卡
            "com.hisense.launcher"                      // 海信
    ));

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null || event.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return;
        CharSequence pkg = event.getPackageName();
        if (pkg == null) return;
        if (!OEM_HOME.contains(pkg.toString())) return;
        if (pkg.toString().equals(getPackageName())) return;

        Intent back = new Intent(this, MainActivity.class);
        back.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
        try {
            startActivity(back);
        } catch (Exception ignored) {
        }
    }

    @Override public void onInterrupt() {
    }
}
