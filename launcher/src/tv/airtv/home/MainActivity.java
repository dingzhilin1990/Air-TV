package tv.airtv.home;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.GridLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.text.Collator;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * Air-TV 桌面 · Flyme 风格：大时钟、圆角图标、深色渐变、只留必要信息。
 * 辅助类都放在本文件末尾做成**顶层类**，不用内部类——
 * javac 21 生成的 InnerClasses 属性会让 build-tools 34 的 d8 崩（R8 NPE）。
 */
public class MainActivity extends Activity {

    static final int COLS = 6;
    static final int ICON_DP = 64;
    static final int RADIUS_DP = 18;
    static final int INK = 0xFF12161C;        // 主文字
    static final int INK2 = 0xFF7A8494;       // 次文字
    static final int ACCENT = 0xFF0A84FF;     // 高亮蓝
    static final int HINT = 0xFFB9C2CF;       // 底部提示

    private final Handler handler = new Handler();
    private final SimpleDateFormat hm = new SimpleDateFormat("HH:mm", Locale.CHINA);
    private final SimpleDateFormat md = new SimpleDateFormat("M月d日 EEEE", Locale.CHINA);

    private TextView clock;
    private TextView date;
    private GridLayout grid;
    private Drawable focusDrawable;
    private Runnable ticker;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(buildUi());
        focusDrawable = makeFocusBackground();
        ticker = new ClockTicker(handler, clock, date, hm, md);
        reloadApps();
        handler.post(ticker);
    }

    @Override protected void onResume() {
        super.onResume();
        reloadApps();
        if (ticker != null) handler.post(ticker);
    }

    @Override protected void onPause() {
        super.onPause();
        if (ticker != null) handler.removeCallbacks(ticker);
    }

    @Override protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        super.onDestroy();
    }

    int dp(float v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    Drawable focusBackground() {
        return focusDrawable;
    }

    private View buildUi() {
        android.widget.FrameLayout root = new android.widget.FrameLayout(this);
        GradientDrawable bg = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{0xFFEDF4FF, 0xFFFBFCFE, 0xFFFFFFFF});
        root.setBackground(bg);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(56), dp(36), dp(56), dp(28));
        root.addView(col, new android.widget.FrameLayout.LayoutParams(-1, -1));

        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.BOTTOM);

        LinearLayout left = new LinearLayout(this);
        left.setOrientation(LinearLayout.VERTICAL);

        clock = new TextView(this);
        clock.setTextColor(INK);
        clock.setTextSize(TypedValue.COMPLEX_UNIT_SP, 72);
        clock.setTypeface(android.graphics.Typeface.create("sans-serif-thin", 0));
        clock.setIncludeFontPadding(false);
        clock.setShadowLayer(dp(10), 0, dp(2), 0x14000000);

        date = new TextView(this);
        date.setTextColor(INK2);
        date.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        date.setPadding(0, dp(2), 0, 0);

        left.addView(clock);
        left.addView(date);

        TextView brand = new TextView(this);
        brand.setText("AIR · TV");
        brand.setTextColor(0x33000000);
        brand.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        brand.setLetterSpacing(0.18f);

        head.addView(left, new LinearLayout.LayoutParams(0, -2, 1f));
        head.addView(brand, new LinearLayout.LayoutParams(-2, -2));
        col.addView(head);

        ScrollView scroll = new ScrollView(this);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setOverScrollMode(View.OVER_SCROLL_NEVER);
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(-1, 0, 1f);
        slp.topMargin = dp(28);
        col.addView(scroll, slp);

        grid = new GridLayout(this);
        grid.setColumnCount(COLS);
        grid.setAlignmentMode(GridLayout.ALIGN_BOUNDS);
        grid.setUseDefaultMargins(false);
        scroll.addView(grid, new ScrollView.LayoutParams(-1, -2));

        TextView hint = new TextView(this);
        hint.setText("OK 打开   返回 关闭");
        hint.setTextColor(HINT);
        hint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        hint.setGravity(Gravity.END);
        col.addView(hint, new LinearLayout.LayoutParams(-1, -2));

        return root;
    }

    private Drawable makeFocusBackground() {
        GradientDrawable d = new GradientDrawable();
        d.setColor(0xFFFFFFFF);
        d.setCornerRadius(dp(22));
        d.setStroke(dp(2), ACCENT);
        return d;
    }

    private void reloadApps() {
        if (grid == null) return;
        grid.removeAllViews();

        PackageManager pm = getPackageManager();
        Intent main = new Intent(Intent.ACTION_MAIN, null);
        main.addCategory(Intent.CATEGORY_LAUNCHER);

        List<ResolveInfo> apps = new ArrayList<>();
        for (ResolveInfo ri : pm.queryIntentActivities(main, 0)) {
            if (getPackageName().equals(ri.activityInfo.packageName)) continue;
            if (!isEnabled(pm, ri)) continue;
            apps.add(ri);
        }
        sortByLabel(apps, pm, Collator.getInstance(Locale.CHINA));

        for (ResolveInfo ri : apps) grid.addView(tile(ri, pm));
    }

    /** 手写插入排序，避免 java.util.Comparator（d8 在 javac21 产出的 Comparator 实现上会崩） */
    private static void sortByLabel(List<ResolveInfo> apps, PackageManager pm, Collator c) {
        for (int i = 1; i < apps.size(); i++) {
            ResolveInfo key = apps.get(i);
            String kl = key.loadLabel(pm).toString();
            int j = i - 1;
            while (j >= 0 && c.compare(apps.get(j).loadLabel(pm).toString(), kl) > 0) {
                apps.set(j + 1, apps.get(j));
                j--;
            }
            apps.set(j + 1, key);
        }
    }

    private boolean isEnabled(PackageManager pm, ResolveInfo ri) {
        try {
            return pm.getApplicationInfo(ri.activityInfo.packageName, 0).enabled;
        } catch (PackageManager.NameNotFoundException e) {
            return false;
        }
    }

    private View tile(ResolveInfo ri, PackageManager pm) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER_HORIZONTAL);
        box.setFocusable(true);
        box.setClickable(true);
        box.setPadding(dp(6), dp(10), dp(6), dp(10));

        ImageView icon = new ImageView(this);
        icon.setImageBitmap(roundIcon(ri.loadIcon(pm), dp(ICON_DP), dp(RADIUS_DP)));
        box.addView(icon, new LinearLayout.LayoutParams(dp(ICON_DP), dp(ICON_DP)));

        TextView name = new TextView(this);
        name.setText(ri.loadLabel(pm));
        name.setTextColor(INK);
        name.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        name.setGravity(Gravity.CENTER);
        name.setSingleLine(true);
        name.setEllipsize(android.text.TextUtils.TruncateAt.END);
        name.setPadding(dp(2), dp(10), dp(2), 0);
        box.addView(name, new LinearLayout.LayoutParams(-1, -2));

        box.setOnClickListener(new OpenOnClick(this, ri));
        box.setOnFocusChangeListener(new FocusFx(this));

        GridLayout.LayoutParams lp = new GridLayout.LayoutParams();
        lp.width = 0;
        lp.height = -2;
        lp.columnSpec = GridLayout.spec(GridLayout.UNDEFINED, 1f);
        lp.setMargins(dp(6), dp(10), dp(6), dp(10));
        box.setLayoutParams(lp);
        return box;
    }

    Bitmap roundIcon(Drawable src, int size, int radius) {
        Bitmap out = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(out);
        Path clip = new Path();
        clip.addRoundRect(new RectF(0, 0, size, size), radius, radius, Path.Direction.CW);
        c.clipPath(clip);
        if (src != null) {
            src.setBounds(0, 0, size, size);
            src.draw(c);
        } else {
            c.drawColor(Color.DKGRAY);
        }
        return out;
    }

    void openApp(ResolveInfo ri) {
        Intent i = new Intent(Intent.ACTION_MAIN);
        i.addCategory(Intent.CATEGORY_LAUNCHER);
        i.setComponent(new ComponentName(ri.activityInfo.packageName, ri.activityInfo.name));
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
        try {
            startActivity(i);
        } catch (Exception ignored) {
        }
    }
}

// ---------------- 顶层辅助类（不用内部类，避开 d8 的 InnerClasses NPE） ----------------

class ClockTicker implements Runnable {
    private final Handler handler;
    private final TextView clock;
    private final TextView date;
    private final SimpleDateFormat hm;
    private final SimpleDateFormat md;

    ClockTicker(Handler h, TextView c, TextView d, SimpleDateFormat hm, SimpleDateFormat md) {
        this.handler = h;
        this.clock = c;
        this.date = d;
        this.hm = hm;
        this.md = md;
    }

    @Override public void run() {
        Date now = new Date();
        clock.setText(hm.format(now));
        date.setText(md.format(now));
        handler.postDelayed(this, 15000);
    }
}

class OpenOnClick implements View.OnClickListener {
    private final MainActivity act;
    private final ResolveInfo info;

    OpenOnClick(MainActivity a, ResolveInfo r) {
        this.act = a;
        this.info = r;
    }

    @Override public void onClick(View v) {
        act.openApp(info);
    }
}

class FocusFx implements View.OnFocusChangeListener {
    private final MainActivity act;

    FocusFx(MainActivity a) {
        this.act = a;
    }

    @Override public void onFocusChange(View v, boolean has) {
        v.animate().scaleX(has ? 1.06f : 1f).scaleY(has ? 1.06f : 1f)
                .setDuration(140).start();
        v.setBackground(has ? act.focusBackground() : null);
        v.setElevation(has ? act.dp(10) : 0);
    }
}
