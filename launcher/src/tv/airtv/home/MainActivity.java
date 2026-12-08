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
    // 两套皮肤共用同一套结构，只换 token：DARK = 深空蓝玻璃，LIGHT = 浅色玻璃
    static boolean LIGHT = false;
    static int INK, INK2, INK3, ACCENT, HAIR, GLASS_A, GLASS_B;
    static int BG_TOP, BG_MID, BG_BOT, GLOW_A, GLOW_B, DOT;

    static void applyTheme(boolean light) {
        LIGHT = light;
        if (light) {
            INK = 0xFF0B1A2B; INK2 = 0xFF3C5570; INK3 = 0xFF6E86A0;
            ACCENT = 0xFF2E7CD6; HAIR = 0x242E7CD6;
            GLASS_A = 0xA6FFFFFF; GLASS_B = 0xB3EBF3FC;
            BG_TOP = 0xFFF7FAFE; BG_MID = 0xFFFDFEFF; BG_BOT = 0xFFFFFFFF;
            GLOW_A = 0x2E3A84D6; GLOW_B = 0x1F2060A8; DOT = 0x142E7CD6;
        } else {
            INK = 0xFFEAF3FF; INK2 = 0xFFB7CCE2; INK3 = 0xFF7E97B2;
            ACCENT = 0xFF4FA8F5; HAIR = 0x297EB6F6;
            GLASS_A = 0x6B38689E; GLASS_B = 0x9E0E2640;
            BG_TOP = 0xFF08182B; BG_MID = 0xFF050D19; BG_BOT = 0xFF040A13;
            GLOW_A = 0x573A84D6; GLOW_B = 0x422060A8; DOT = 0x177EB6F6;
        }
    }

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
        applyTheme(prefs().getBoolean("light", false));
        setContentView(buildUi());
        focusDrawable = makeFocusBackground();
        ticker = new ClockTicker(handler, clock, date, hm, md);
        reloadApps();
        handler.post(ticker);
    }

    private android.content.SharedPreferences prefs() {
        return getSharedPreferences("home", MODE_PRIVATE);
    }

    /** 菜单键切换深空 / 浅色，写进偏好，下次开机保持。 */
    @Override public boolean onKeyDown(int keyCode, android.view.KeyEvent event) {
        if (keyCode == android.view.KeyEvent.KEYCODE_MENU) {
            prefs().edit().putBoolean("light", !LIGHT).apply();
            recreate();
            return true;
        }
        return super.onKeyDown(keyCode, event);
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
        root.setBackgroundColor(BG_BOT);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(56), dp(36), dp(56), dp(28));
        root.addView(new Backdrop(this), new android.widget.FrameLayout.LayoutParams(-1, -1));
        root.addView(col, new android.widget.FrameLayout.LayoutParams(-1, -1));

        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.BOTTOM);

        LinearLayout left = new LinearLayout(this);
        left.setOrientation(LinearLayout.VERTICAL);

        clock = new TextView(this);
        clock.setTextColor(INK);
        clock.setTextSize(TypedValue.COMPLEX_UNIT_SP, 76);
        clock.setTypeface(android.graphics.Typeface.SERIF);
        clock.setIncludeFontPadding(false);
        clock.setShadowLayer(dp(16), 0, dp(6), LIGHT ? 0x1F2E7CD6 : 0x474FA8F5);

        date = new TextView(this);
        date.setTextColor(INK3);
        date.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        date.setPadding(0, dp(2), 0, 0);

        left.addView(clock);

        LinearLayout dateRow = new LinearLayout(this);
        dateRow.setOrientation(LinearLayout.HORIZONTAL);
        dateRow.setGravity(Gravity.CENTER_VERTICAL);
        View dot = new View(this);
        GradientDrawable dotBg = new GradientDrawable();
        dotBg.setColor(ACCENT);
        dotBg.setCornerRadius(dp(2));
        dot.setBackground(dotBg);
        LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(dp(6), dp(6));
        dlp.rightMargin = dp(8);
        dateRow.addView(dot, dlp);
        dateRow.addView(date);
        left.addView(dateRow);

        TextView brand = new TextView(this);
        brand.setText("AIR · TV");
        brand.setTextColor(INK3);
        brand.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        brand.setLetterSpacing(0.26f);

        head.addView(left, new LinearLayout.LayoutParams(0, -2, 1f));
        head.addView(brand, new LinearLayout.LayoutParams(-2, -2));
        col.addView(head);

        // 标题下的渐隐细线（科技感：从蓝到透明）
        View rule = new View(this);
        GradientDrawable ruleBg = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{HAIR, 0x0D7EB6F6, 0x007EB6F6});
        rule.setBackground(ruleBg);
        LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(-1, dp(1));
        rlp.topMargin = dp(18);
        col.addView(rule, rlp);

        ScrollView scroll = new ScrollView(this);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setOverScrollMode(View.OVER_SCROLL_NEVER);
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(-1, 0, 1f);
        slp.topMargin = dp(24);
        col.addView(scroll, slp);

        grid = new GridLayout(this);
        grid.setColumnCount(COLS);
        grid.setAlignmentMode(GridLayout.ALIGN_BOUNDS);
        grid.setUseDefaultMargins(false);
        scroll.addView(grid, new ScrollView.LayoutParams(-1, -2));

        TextView hint = new TextView(this);
        hint.setText("OK 打开   菜单 换肤   返回 关闭");
        hint.setTextColor(INK3);
        hint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        hint.setGravity(Gravity.END);
        col.addView(hint, new LinearLayout.LayoutParams(-1, -2));

        return root;
    }

    private Drawable makeFocusBackground() {
        GradientDrawable d = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{LIGHT ? 0xCCFFFFFF : 0x7A2B5C90,
                          LIGHT ? 0xD9E8F1FB : 0xB3123352});
        d.setCornerRadius(dp(18));
        d.setStroke(dp(1), ACCENT);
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
        GradientDrawable glass = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{GLASS_A, GLASS_B});
        glass.setCornerRadius(dp(RADIUS_DP));
        glass.setStroke(dp(1), HAIR);
        icon.setBackground(glass);
        icon.setPadding(dp(7), dp(7), dp(7), dp(7));
        LinearLayout.LayoutParams ilp = new LinearLayout.LayoutParams(
                dp(ICON_DP + 14), dp(ICON_DP + 14));
        box.addView(icon, ilp);

        TextView name = new TextView(this);
        name.setText(ri.loadLabel(pm));
        name.setTextColor(INK2);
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

/** 点阵 + 四角 HUD 线：轻量自绘，不引第三方库。 */
class Backdrop extends View {
    private final android.graphics.Paint base = new android.graphics.Paint();
    private final android.graphics.Paint glow1 = new android.graphics.Paint();
    private final android.graphics.Paint glow2 = new android.graphics.Paint();
    private final android.graphics.Paint dotPaint = new android.graphics.Paint();
    private final android.graphics.Paint linePaint = new android.graphics.Paint();
    private final float d;
    private final int step;
    private final int corner;

    Backdrop(android.content.Context c) {
        super(c);
        d = c.getResources().getDisplayMetrics().density;
        step = Math.round(26 * d);
        corner = Math.round(26 * d);
        dotPaint.setColor(MainActivity.DOT);
        dotPaint.setStyle(android.graphics.Paint.Style.FILL);
        dotPaint.setAntiAlias(true);
        linePaint.setColor(MainActivity.HAIR);
        linePaint.setStyle(android.graphics.Paint.Style.STROKE);
        linePaint.setStrokeWidth(Math.max(1f, d));
        linePaint.setAntiAlias(true);
        setWillNotDraw(false);
    }

    @Override protected void onSizeChanged(int w, int h, int ow, int oh) {
        super.onSizeChanged(w, h, ow, oh);
        base.setShader(new android.graphics.LinearGradient(
                0, 0, 0, h, new int[]{MainActivity.BG_TOP, MainActivity.BG_MID, MainActivity.BG_BOT},
                new float[]{0f, .55f, 1f}, android.graphics.Shader.TileMode.CLAMP));
        glow1.setShader(new android.graphics.RadialGradient(
                w * .5f, -h * .18f, w * .55f,
                new int[]{MainActivity.GLOW_A, 0x00000000}, null,
                android.graphics.Shader.TileMode.CLAMP));
        glow2.setShader(new android.graphics.RadialGradient(
                w * .92f, h * .06f, w * .35f,
                new int[]{MainActivity.GLOW_B, 0x00000000}, null,
                android.graphics.Shader.TileMode.CLAMP));
    }

    @Override protected void onDraw(android.graphics.Canvas c) {
        int w = getWidth(), h = getHeight();
        c.drawRect(0, 0, w, h, base);
        c.drawRect(0, 0, w, h, glow1);
        c.drawRect(0, 0, w, h, glow2);
        for (int y = step; y < h; y += step) {
            for (int x = step; x < w; x += step) {
                c.drawCircle(x, y, 0.9f * d, dotPaint);
            }
        }
        int m = Math.round(22 * d);
        drawCorner(c, m, m, 1, 1);
        drawCorner(c, w - m, m, -1, 1);
        drawCorner(c, m, h - m, 1, -1);
        drawCorner(c, w - m, h - m, -1, -1);
    }

    private void drawCorner(android.graphics.Canvas c, int x, int y, int sx, int sy) {
        c.drawLine(x, y, x + sx * corner, y, linePaint);
        c.drawLine(x, y, x, y + sy * corner, linePaint);
    }
}
