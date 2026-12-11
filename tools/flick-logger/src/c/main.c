/*
 * Flick Logger - test tool for the KOReader Page Turner wrist-turn gesture.
 *
 * Uses the same roll measurement as the page turner: angle of gravity in the
 * watch's X/Z plane, and the largest change of that angle within 0.6 s.
 * Each movement above 15 deg is recorded as a "peak" with the sensitivity
 * level (1..5) that would have caught it.
 *
 *   SELECT : clear the list        DOWN : toggle raw sample logging (pebble logs)
 *   UP     : mark (log line + vibrate), e.g. "now I start reading normally"
 */
#include <pebble.h>

#define WINDOW 15
#define MIN_XZ 300
#define START_DEG 15
#define END_DEG 8
#define MAX_PEAKS 6

static const int s_levels[5] = { 70, 58, 48, 40, 32 };

static Window *s_window;
static TextLayer *s_live, *s_list;
static char s_live_buf[96], s_list_buf[160];

static int32_t s_hist[WINDOW];
static int s_count = 0;
static bool s_in_gesture = false;
static int s_peak = 0;          /* deg, current gesture */
static int s_peaks[MAX_PEAKS];
static int s_npeaks = 0;
static int s_idle_max = 0;      /* largest change outside gestures */
static bool s_raw_log = false;
static int s_roll = 0, s_dev = 0;
static bool s_valid = false;

static int32_t prv_diff(int32_t a, int32_t b) {
  int32_t d = (a - b) % TRIG_MAX_ANGLE;
  if (d > TRIG_MAX_ANGLE / 2) d -= TRIG_MAX_ANGLE;
  if (d < -TRIG_MAX_ANGLE / 2) d += TRIG_MAX_ANGLE;
  return d;
}

static int prv_level_for(int deg) {
  for (int i = 0; i < 5; i++) {
    if (deg >= s_levels[i]) return i + 1;  /* least sensitive level that fires */
  }
  return 0;
}

static void prv_render(void) {
  snprintf(s_live_buf, sizeof(s_live_buf), "roll %d°%s\nturn 0.6s: %d°\nidle max: %d°%s",
           s_roll, s_valid ? "" : " (?)", s_dev, s_idle_max, s_raw_log ? "\nRAW LOG" : "");
  text_layer_set_text(s_live, s_live_buf);

  int len = snprintf(s_list_buf, sizeof(s_list_buf), "Peaks (deg -> level):\n");
  for (int i = s_npeaks - 1; i >= 0 && len < (int)sizeof(s_list_buf) - 1; i--) {
    int lv = prv_level_for(s_peaks[i]);
    len += snprintf(s_list_buf + len, sizeof(s_list_buf) - len,
                    lv ? "%d° -> %d+\n" : "%d° -> none\n", s_peaks[i], lv);
  }
  text_layer_set_text(s_list, s_list_buf);
}

static void prv_sample(const AccelData *a) {
  int32_t x = a->x, z = a->z;
  if (s_raw_log) {
    APP_LOG(APP_LOG_LEVEL_INFO, "raw,%d,%d,%d,%d", a->x, a->y, a->z, a->did_vibrate);
  }
  s_valid = x * x + z * z >= MIN_XZ * MIN_XZ;
  if (!s_valid) {
    s_count = 0;
    return;
  }
  int32_t ang = atan2_lookup((int16_t)x, (int16_t)(-z));
  s_roll = (int)(ang * 360 / TRIG_MAX_ANGLE);
  if (s_roll > 180) s_roll -= 360;

  if (s_count < WINDOW) {
    s_hist[s_count++] = ang;
  } else {
    memmove(s_hist, s_hist + 1, sizeof(int32_t) * (WINDOW - 1));
    s_hist[WINDOW - 1] = ang;
  }
  int32_t max_dev = 0;
  for (int i = 0; i < s_count - 1; i++) {
    int32_t d = prv_diff(ang, s_hist[i]);
    if (d < 0) d = -d;
    if (d > max_dev) max_dev = d;
  }
  s_dev = (int)(max_dev * 360 / TRIG_MAX_ANGLE);

  if (!s_in_gesture) {
    if (s_dev >= START_DEG) {
      s_in_gesture = true;
      s_peak = s_dev;
    } else if (s_dev > s_idle_max) {
      s_idle_max = s_dev;
    }
  } else {
    if (s_dev > s_peak) s_peak = s_dev;
    if (s_dev <= END_DEG && s_count == WINDOW) {
      s_in_gesture = false;
      if (s_npeaks == MAX_PEAKS) {
        memmove(s_peaks, s_peaks + 1, sizeof(int) * (MAX_PEAKS - 1));
        s_npeaks--;
      }
      s_peaks[s_npeaks++] = s_peak;
      APP_LOG(APP_LOG_LEVEL_INFO, "peak,%d,level,%d", s_peak, prv_level_for(s_peak));
    }
  }
}

static void prv_accel(AccelData *data, uint32_t n) {
  for (uint32_t i = 0; i < n; i++) {
    if (!data[i].did_vibrate) prv_sample(&data[i]);
  }
  prv_render();
}

static void prv_select(ClickRecognizerRef r, void *c) {
  s_npeaks = 0;
  s_idle_max = 0;
  prv_render();
}
static void prv_down(ClickRecognizerRef r, void *c) {
  s_raw_log = !s_raw_log;
  prv_render();
}
static void prv_up(ClickRecognizerRef r, void *c) {
  APP_LOG(APP_LOG_LEVEL_INFO, "mark");
  vibes_short_pulse();
}
static void prv_clicks(void *c) {
  window_single_click_subscribe(BUTTON_ID_SELECT, prv_select);
  window_single_click_subscribe(BUTTON_ID_DOWN, prv_down);
  window_single_click_subscribe(BUTTON_ID_UP, prv_up);
}

static void prv_load(Window *w) {
  Layer *root = window_get_root_layer(w);
  GRect b = layer_get_bounds(root);
  int inset = PBL_IF_ROUND_ELSE(18, 4);
  s_live = text_layer_create(GRect(inset, PBL_IF_ROUND_ELSE(20, 0), b.size.w - 2 * inset, 72));
  text_layer_set_font(s_live, fonts_get_system_font(FONT_KEY_GOTHIC_18_BOLD));
  s_list = text_layer_create(GRect(inset, PBL_IF_ROUND_ELSE(92, 74), b.size.w - 2 * inset, b.size.h - 74));
  text_layer_set_font(s_list, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(s_live, PBL_IF_ROUND_ELSE(GTextAlignmentCenter, GTextAlignmentLeft));
  text_layer_set_text_alignment(s_list, PBL_IF_ROUND_ELSE(GTextAlignmentCenter, GTextAlignmentLeft));
  layer_add_child(root, text_layer_get_layer(s_live));
  layer_add_child(root, text_layer_get_layer(s_list));
  prv_render();
}
static void prv_unload(Window *w) {
  text_layer_destroy(s_live);
  text_layer_destroy(s_list);
}

int main(void) {
  s_window = window_create();
  window_set_click_config_provider(s_window, prv_clicks);
  window_set_window_handlers(s_window, (WindowHandlers){ .load = prv_load, .unload = prv_unload });
  window_stack_push(s_window, true);
  accel_data_service_subscribe(5, prv_accel);
  accel_service_set_sampling_rate(ACCEL_SAMPLING_25HZ);
  app_event_loop();
  accel_data_service_unsubscribe();
  window_destroy(s_window);
}
