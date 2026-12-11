/*
 * KOReader Page Turner - Pebble watchapp
 *
 * Watch --AppMessage--> phone (PebbleKit JS) --HTTP--> KOReader plugin on the e-reader.
 *
 * Buttons (default, can be swapped up/down in settings):
 *   DOWN / SELECT  : next page          long DOWN   : next chapter
 *   UP             : previous page      long UP     : previous chapter
 *   long SELECT    : toggle frontlight  SELECT when no book is open: open last book
 *   BACK           : previous page      hold BACK   : exit the app (0.5 s)
 *
 * Optional gesture (settings): wrist turn (rotate forearm ~90 deg) or shake = next page.
 *
 * Short presses act on release; holds act once the hold time is reached.
 */
#include <pebble.h>

/* ---------------------------------------------------------------------------
 * Constants (command codes must match src/pkjs/index.js)
 * ------------------------------------------------------------------------- */
enum {
  CMD_STATUS = 0,
  CMD_NEXT = 1,
  CMD_PREV = 2,
  CMD_NEXTCH = 3,
  CMD_PREVCH = 4,
  CMD_LIGHT = 5,
  CMD_OPEN = 6
};

/* Persistent storage keys */
#define PKEY_VIBRATE_OK 1
#define PKEY_WRIST_FLICK 2
#define PKEY_SWAP_BUTTONS 3
#define PKEY_GESTURE_MODE 4
#define PKEY_SHAKE_SENS 5
#define PKEY_TURN_SENS 6

enum { GESTURE_OFF = 0, GESTURE_TURN = 1, GESTURE_SHAKE = 2 };

#define QUEUE_LEN 8
#define MAX_N 20
#define LONG_PRESS_MS 450   /* hold UP/DOWN/SELECT: chapter / frontlight */
#define REFRESH_MS 60000
#define FLICK_DEBOUNCE_MS 1000
#define BACK_EXIT_MS 500
/* Accelerometer gesture tuning (25 Hz sampling, 1 g = ~1000) */
#define ACC_HZ ACCEL_SAMPLING_25HZ
#define ACC_BATCH 5
#define TURN_WINDOW 15            /* samples looked back (~600 ms) */
#define TURN_MIN_XZ 300           /* enough gravity in the X/Z plane to measure roll */
#define RETRY_DELAY_MS 300
#define PENDING_TIMEOUT_MS 8000
#define TOAST_MS 2500

#define INBOX_SIZE 512
#define OUTBOX_SIZE 128

/* ---------------------------------------------------------------------------
 * Types / state
 * ------------------------------------------------------------------------- */
typedef struct {
  uint8_t cmd;
  uint8_t n;
  uint32_t seq;
} Command;

typedef enum {
  CONN_CONNECTING = 0,
  CONN_OK,
  CONN_ERROR
} ConnState;

/* UI */
static Window *s_window;
static Layer *s_top_layer;         /* clock, connection dot, e-reader battery */
static TextLayer *s_page_layer;
static TextLayer *s_total_layer;   /* "of 152 · 28%" */
static TextLayer *s_chapter_layer;
static TextLayer *s_left_layer;
static Layer *s_bar_layer;
static bool s_large_layout;
static GFont s_font_top;

/* Text buffers: static so they outlive every text_layer_set_text() call */
static char s_time_buf[8];
static char s_page_buf[24];
static char s_total_buf[32];
static char s_chapter_buf[96];
static char s_title_buf[96];
static char s_err_buf[96];
static char s_left_buf[96];   /* also holds toasts (up to 96 bytes) */
static char s_toast_buf[96];

/* Settings (persisted) */
static bool s_vibrate_ok = false;
static int s_gesture_mode = GESTURE_OFF;
static int s_shake_sens = 3;      /* 1 (least) .. 5 (most sensitive) */
static int s_turn_sens = 4;       /* 1 (least) .. 5 (most sensitive) */
static bool s_swap_buttons = false;

/* Reader state as last reported */
static ConnState s_conn = CONN_CONNECTING;
static bool s_phone_connected = true;
static bool s_have_data = false;   /* at least one answer from the e-reader */
static bool s_reader = false;
static bool s_have_page = false;
static int s_page = 0;
static int s_total = 0;
static int s_pct = 0;
static int s_left = -1;
static int s_bat = -1;
static bool s_light = false;

/* Optimistic display */
static int s_display_page = 0;
static uint32_t s_seq_counter = 0;       /* last sequence number handed out */
static uint32_t s_latest_user_seq = 0;   /* seq of the newest user command */
static uint32_t s_acked_seq = 0;         /* highest seq answered (or given up) */

/* Outgoing queue */
static Command s_queue[QUEUE_LEN];
static int s_queue_count = 0;
static Command s_current;
static bool s_in_flight = false;
static int s_retries = 0;

/* Timers */
static AppTimer *s_retry_timer = NULL;
static AppTimer *s_refresh_timer = NULL;
static AppTimer *s_pending_timer = NULL;
static AppTimer *s_toast_timer = NULL;

/* Gestures */
static bool s_accel_subscribed = false;
static uint64_t s_last_flick_ms = 0;
static int32_t s_turn_hist[TURN_WINDOW];
static int s_turn_count = 0;
static bool s_turn_armed = true;
static uint64_t s_shake_peak_ms = 0;

/* ---------------------------------------------------------------------------
 * Helpers
 * ------------------------------------------------------------------------- */
static uint64_t prv_now_ms(void) {
  time_t sec;
  uint16_t ms;
  time_ms(&sec, &ms);
  return ((uint64_t)sec) * 1000 + ms;
}

/* Remove a trailing, incomplete UTF-8 sequence (after truncation). */
static void prv_utf8_trim(char *s) {
  size_t len = strlen(s);
  if (len == 0) {
    return;
  }
  /* Walk back over continuation bytes to the lead byte of the last char */
  size_t i = len;
  size_t cont = 0;
  while (i > 0 && (((unsigned char)s[i - 1]) & 0xC0) == 0x80 && cont < 4) {
    i--;
    cont++;
  }
  if (i == 0) {
    s[0] = '\0';
    return;
  }
  unsigned char lead = (unsigned char)s[i - 1];
  size_t need;
  if (lead < 0x80) {
    need = 0;
  } else if ((lead & 0xE0) == 0xC0) {
    need = 1;
  } else if ((lead & 0xF0) == 0xE0) {
    need = 2;
  } else if ((lead & 0xF8) == 0xF0) {
    need = 3;
  } else {
    s[i - 1] = '\0'; /* invalid lead byte */
    return;
  }
  if (cont < need) {
    s[i - 1] = '\0';
  }
}

static void prv_copy_str(char *dst, size_t size, const char *src) {
  if (!src) {
    dst[0] = '\0';
    return;
  }
  strncpy(dst, src, size - 1);
  dst[size - 1] = '\0';
  prv_utf8_trim(dst);
}

static int32_t prv_tuple_int(const Tuple *t) {
  if (!t) {
    return 0;
  }
  switch (t->type) {
    case TUPLE_INT:
      if (t->length == 1) return t->value->int8;
      if (t->length == 2) return t->value->int16;
      return t->value->int32;
    case TUPLE_UINT:
      if (t->length == 1) return t->value->uint8;
      if (t->length == 2) return t->value->uint16;
      return (int32_t)t->value->uint32;
    case TUPLE_CSTRING:
      /* Be lenient: "1"/"true" count as true for booleans */
      if (t->length > 0) {
        const char *cs = (const char *)t->value;
        if (cs[0] == '1' || cs[0] == 't') {
          return 1;
        }
      }
      return 0;
    default:
      return 0;
  }
}

static bool prv_is_pending(void) {
  return s_acked_seq < s_latest_user_seq;
}

/* ---------------------------------------------------------------------------
 * Vibration
 * ------------------------------------------------------------------------- */
static void prv_vibe_success(void) {
  if (!s_vibrate_ok) {
    return;
  }
  static const uint32_t segments[] = { 30 };
  VibePattern pat = {
    .durations = segments,
    .num_segments = ARRAY_LENGTH(segments),
  };
  vibes_enqueue_custom_pattern(pat);
}

static void prv_vibe_error(void) {
  vibes_double_pulse();
}

/* ---------------------------------------------------------------------------
 * Rendering
 * ------------------------------------------------------------------------- */
static int prv_current_pct(void) {
  if (prv_is_pending() && s_have_page && s_total > 0) {
    int p = (s_display_page * 100) / s_total;
    if (p < 0) p = 0;
    if (p > 100) p = 100;
    return p;
  }
  return s_pct;
}

static bool prv_show_page(void) {
  return s_have_data && s_reader && s_have_page;
}

/* Thin progress bar, no outline */
static void prv_bar_update_proc(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  int r = b.size.h / 2;
  graphics_context_set_fill_color(ctx, PBL_IF_COLOR_ELSE(GColorLightGray, GColorBlack));
#if !defined(PBL_COLOR)
  /* B/W: draw the track as an outline so the fill stays visible */
  graphics_context_set_stroke_color(ctx, GColorBlack);
  graphics_draw_round_rect(ctx, b, r);
#else
  graphics_fill_rect(ctx, b, r, GCornersAll);
#endif
  int w = (b.size.w * prv_current_pct()) / 100;
  if (w > 0) {
    if (w < b.size.h) w = b.size.h;
    GColor fill = prv_is_pending() ? PBL_IF_COLOR_ELSE(GColorVividCerulean, GColorBlack)
                                   : PBL_IF_COLOR_ELSE(GColorCobaltBlue, GColorBlack);
    graphics_context_set_fill_color(ctx, fill);
    graphics_fill_rect(ctx, GRect(0, 0, w, b.size.h), r, GCornersAll);
  }
}

/* Top bar: connection dot (left), clock (centre), e-reader battery (right) */
static void prv_top_update_proc(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  int h = b.size.h;

  graphics_context_set_text_color(ctx, GColorBlack);
  graphics_draw_text(ctx, s_time_buf, s_font_top, GRect(0, -3, b.size.w, h + 4),
                     GTextOverflowModeFill, GTextAlignmentCenter, NULL);

  /* Connection dot: filled = connected, ring = connecting/busy, cross = error */
  int dr = s_large_layout ? 4 : 3;
  GPoint c = GPoint(PBL_IF_ROUND_ELSE(b.size.w / 2 - 40, dr + 2), h / 2);
  bool error = (s_conn == CONN_ERROR || !s_phone_connected);
  GColor dot = error ? PBL_IF_COLOR_ELSE(GColorRed, GColorBlack)
             : (s_conn == CONN_OK && !prv_is_pending()) ? PBL_IF_COLOR_ELSE(GColorIslamicGreen, GColorBlack)
             : PBL_IF_COLOR_ELSE(GColorChromeYellow, GColorBlack);
  if (error) {
    graphics_context_set_stroke_color(ctx, dot);
    graphics_context_set_stroke_width(ctx, 2);
    graphics_draw_line(ctx, GPoint(c.x - dr, c.y - dr), GPoint(c.x + dr, c.y + dr));
    graphics_draw_line(ctx, GPoint(c.x - dr, c.y + dr), GPoint(c.x + dr, c.y - dr));
    graphics_context_set_stroke_width(ctx, 1);
  } else if (s_conn == CONN_OK && !prv_is_pending()) {
    graphics_context_set_fill_color(ctx, dot);
    graphics_fill_circle(ctx, c, dr);
  } else {
    graphics_context_set_stroke_color(ctx, dot);
    graphics_context_set_stroke_width(ctx, 2);
    graphics_draw_circle(ctx, c, dr - 1);
    graphics_context_set_stroke_width(ctx, 1);
  }

#if !defined(PBL_ROUND)
  /* E-reader battery: small battery glyph + percentage */
  if (s_bat >= 0) {
    static char bat_buf[12];
    snprintf(bat_buf, sizeof(bat_buf), "%d%%", s_bat);
    int text_w = graphics_text_layout_get_content_size(
        bat_buf, s_font_top, GRect(0, 0, b.size.w, h + 4), GTextOverflowModeFill,
        GTextAlignmentRight).w + 2;   /* measured, so "100%" fits too */
    int bw = s_large_layout ? 14 : 11;
    int bh = s_large_layout ? 8 : 7;
    int bx = b.size.w - text_w - bw - 3;
    int by = (h - bh) / 2;
    graphics_context_set_stroke_color(ctx, GColorBlack);
    graphics_draw_rect(ctx, GRect(bx, by, bw, bh));
    graphics_context_set_fill_color(ctx, GColorBlack);
    graphics_fill_rect(ctx, GRect(bx + bw, by + 2, 2, bh - 4), 0, GCornerNone);
    int fw = ((bw - 4) * s_bat) / 100;
    if (fw > 0) {
      graphics_context_set_fill_color(ctx, (s_bat <= 15) ? PBL_IF_COLOR_ELSE(GColorRed, GColorBlack)
                                                          : GColorBlack);
      graphics_fill_rect(ctx, GRect(bx + 2, by + 2, fw, bh - 4), 0, GCornerNone);
    }
    graphics_draw_text(ctx, bat_buf, s_font_top, GRect(b.size.w - text_w, -3, text_w, h + 4),
                       GTextOverflowModeFill, GTextAlignmentRight, NULL);
  }
#endif
}

static void prv_update_time(void) {
  time_t now = time(NULL);
  struct tm *t = localtime(&now);
  strftime(s_time_buf, sizeof(s_time_buf), clock_is_24h_style() ? "%H:%M" : "%I:%M", t);
  if (!clock_is_24h_style() && s_time_buf[0] == '0') {
    memmove(s_time_buf, s_time_buf + 1, strlen(s_time_buf)); /* "09:41" -> "9:41" */
  }
  if (s_top_layer) {
    layer_mark_dirty(s_top_layer);
  }
}

static void prv_tick_handler(struct tm *tick_time, TimeUnits units_changed) {
  prv_update_time();
}

static void prv_render(void) {
  if (!s_page_layer) {
    return; /* window not loaded */
  }
  bool pending = prv_is_pending();
  layer_mark_dirty(s_top_layer);

  /* --- page number and "of total · pct" --- */
  bool show_page = prv_show_page();
  if (show_page) {
    snprintf(s_page_buf, sizeof(s_page_buf), "%d", s_display_page);
    if (s_total > 0) {
      snprintf(s_total_buf, sizeof(s_total_buf), "of %d  \xc2\xb7  %d%%", s_total, prv_current_pct());
    } else {
      s_total_buf[0] = '\0';
    }
  } else {
    s_page_buf[0] = '\0';
    s_total_buf[0] = '\0';
  }
  text_layer_set_text(s_page_layer, s_page_buf);
  text_layer_set_text_color(s_page_layer,
      (pending || s_conn == CONN_ERROR) ? PBL_IF_COLOR_ELSE(GColorDarkGray, GColorBlack)
                                        : GColorBlack);
  text_layer_set_text(s_total_layer, s_total_buf);
  layer_set_hidden(s_bar_layer, !show_page);
  layer_mark_dirty(s_bar_layer);

  /* --- chapter / main message --- */
  const char *main_text;
  if (!s_phone_connected && !s_have_data) {
    main_text = "No connection to phone";
  } else if (s_conn == CONN_ERROR) {
    main_text = s_err_buf[0] ? s_err_buf : "Reader unreachable";
  } else if (!s_have_data) {
    main_text = "Connecting...";
  } else if (!s_reader) {
    main_text = "No book open";
  } else {
    main_text = s_chapter_buf;
  }
  text_layer_set_text(s_chapter_layer, main_text);

  /* --- second line: toast, hint, or pages left in chapter --- */
  if (s_toast_buf[0]) {
    snprintf(s_left_buf, sizeof(s_left_buf), "%s", s_toast_buf);
  } else if (!s_phone_connected) {
    snprintf(s_left_buf, sizeof(s_left_buf), "%s", "Phone disconnected");
  } else if (s_conn == CONN_ERROR) {
    snprintf(s_left_buf, sizeof(s_left_buf), "%s", "Press a button to retry");
  } else if (s_have_data && !s_reader) {
    snprintf(s_left_buf, sizeof(s_left_buf), "%s", "SELECT: open last book");
  } else if (s_have_data && s_left >= 0) {
    int left = s_left;
    if (pending && s_have_page) {
      left -= (s_display_page - s_page);
      if (left < 0) left = 0;
    }
    if (left == 0) {
      snprintf(s_left_buf, sizeof(s_left_buf), "%s", "Last page of chapter");
    } else {
      snprintf(s_left_buf, sizeof(s_left_buf), "%d %s left in chapter", left, left == 1 ? "page" : "pages");
    }
  } else {
    s_left_buf[0] = '\0';
  }
  text_layer_set_text(s_left_layer, s_left_buf);
}

/* ---------------------------------------------------------------------------
 * Toast (temporary message in the "left" line)
 * ------------------------------------------------------------------------- */
static void prv_toast_timer_cb(void *context) {
  s_toast_timer = NULL;
  s_toast_buf[0] = '\0';
  prv_render();
}

static void prv_show_toast(const char *text) {
  prv_copy_str(s_toast_buf, sizeof(s_toast_buf), text);
  if (s_toast_timer) {
    app_timer_reschedule(s_toast_timer, TOAST_MS);
  } else {
    s_toast_timer = app_timer_register(TOAST_MS, prv_toast_timer_cb, NULL);
  }
  prv_render();
}

/* ---------------------------------------------------------------------------
 * Pending timeout: never leave the optimistic display hanging
 * ------------------------------------------------------------------------- */
static void prv_pending_timer_cb(void *context) {
  s_pending_timer = NULL;
  if (prv_is_pending()) {
    s_acked_seq = s_latest_user_seq;
    s_display_page = s_page;
    prv_render();
  }
}

static void prv_arm_pending_timer(void) {
  if (s_pending_timer) {
    app_timer_reschedule(s_pending_timer, PENDING_TIMEOUT_MS);
  } else {
    s_pending_timer = app_timer_register(PENDING_TIMEOUT_MS, prv_pending_timer_cb, NULL);
  }
}

/* ---------------------------------------------------------------------------
 * Outgoing queue
 * ------------------------------------------------------------------------- */
static void prv_pump(void);

static void prv_mark_acked(uint32_t seq) {
  if (seq > s_acked_seq) {
    s_acked_seq = seq;
  }
}

static void prv_give_up_current(void) {
  s_in_flight = false;
  s_retries = 0;
  prv_mark_acked(s_current.seq);
  if (s_current.cmd != CMD_STATUS) {
    prv_vibe_error();
    if (!prv_is_pending()) {
      s_display_page = s_page;
    }
    prv_show_toast("Phone unreachable");
  } else {
    prv_render();
  }
}

static void prv_send_failed(void);

static void prv_send_current(void) {
  DictionaryIterator *iter = NULL;
  AppMessageResult res = app_message_outbox_begin(&iter);
  if (res != APP_MSG_OK || !iter) {
    APP_LOG(APP_LOG_LEVEL_WARNING, "outbox_begin failed: %d", (int)res);
    prv_send_failed();
    return;
  }
  dict_write_int32(iter, MESSAGE_KEY_CMD, (int32_t)s_current.cmd);
  dict_write_int32(iter, MESSAGE_KEY_N, (int32_t)s_current.n);
  dict_write_int32(iter, MESSAGE_KEY_SEQ, (int32_t)s_current.seq);
  res = app_message_outbox_send();
  if (res != APP_MSG_OK) {
    APP_LOG(APP_LOG_LEVEL_WARNING, "outbox_send failed: %d", (int)res);
    prv_send_failed();
  }
}

static void prv_retry_timer_cb(void *context) {
  s_retry_timer = NULL;
  if (s_in_flight) {
    prv_send_current();
  }
}

static void prv_send_failed(void) {
  if (s_retries < 1 && s_phone_connected) {
    s_retries++;
    if (!s_retry_timer) {
      s_retry_timer = app_timer_register(RETRY_DELAY_MS, prv_retry_timer_cb, NULL);
    }
    return;
  }
  prv_give_up_current();
  prv_pump();
}

static void prv_pump(void) {
  if (s_in_flight || s_retry_timer || s_queue_count == 0) {
    return;
  }
  s_current = s_queue[0];
  for (int i = 1; i < s_queue_count; i++) {
    s_queue[i - 1] = s_queue[i];
  }
  s_queue_count--;
  s_retries = 0;
  s_in_flight = true;
  prv_send_current();
}

/* Queue a command; consecutive next/next or prev/prev are merged into n. */
static void prv_enqueue(uint8_t cmd) {
  bool user = (cmd != CMD_STATUS);

  if (!user) {
    /* No need for a second status request if one is already waiting */
    for (int i = 0; i < s_queue_count; i++) {
      if (s_queue[i].cmd == CMD_STATUS) {
        prv_pump();
        return;
      }
    }
  }

  uint32_t seq = ++s_seq_counter;
  if (user) {
    s_latest_user_seq = seq;
    prv_arm_pending_timer();
  }

  if ((cmd == CMD_NEXT || cmd == CMD_PREV) && s_queue_count > 0) {
    Command *tail = &s_queue[s_queue_count - 1];
    if (tail->cmd == cmd && tail->n < MAX_N) {
      tail->n++;
      tail->seq = seq;
      prv_pump();
      return;
    }
  }

  if (s_queue_count >= QUEUE_LEN) {
    /* Queue full: drop the oldest entry */
    prv_mark_acked(s_queue[0].seq);
    for (int i = 1; i < s_queue_count; i++) {
      s_queue[i - 1] = s_queue[i];
    }
    s_queue_count--;
  }
  s_queue[s_queue_count].cmd = cmd;
  s_queue[s_queue_count].n = 1;
  s_queue[s_queue_count].seq = seq;
  s_queue_count++;
  prv_pump();
}

/* ---------------------------------------------------------------------------
 * Actions
 * ------------------------------------------------------------------------- */
static void prv_action_page(bool forward) {
  if (s_have_data && s_reader && s_have_page) {
    int p = s_display_page + (forward ? 1 : -1);
    if (p < 1) p = 1;
    if (s_total > 0 && p > s_total) p = s_total;
    s_display_page = p;
  }
  prv_enqueue(forward ? CMD_NEXT : CMD_PREV);
  prv_render();
}

static void prv_action_chapter(bool forward) {
  prv_enqueue(forward ? CMD_NEXTCH : CMD_PREVCH);
  prv_render();
}

static void prv_action_light(void) {
  prv_enqueue(CMD_LIGHT);
  prv_render();
}

static void prv_action_open(void) {
  prv_enqueue(CMD_OPEN);
  prv_render();
}

/* ---------------------------------------------------------------------------
 * Buttons
 * ------------------------------------------------------------------------- */
/*
 * Buttons use raw press/release events instead of the SDK's click recognizers:
 * a short press acts on *release*, a hold acts once the hold time is reached,
 * and a hold never also triggers the short action.
 */
typedef struct {
  ButtonId id;
  AppTimer *timer;
  bool held;      /* hold action already fired for this press */
  bool down;
} ButtonState;

static ButtonState s_buttons[3] = {
  { BUTTON_ID_UP, NULL, false, false },
  { BUTTON_ID_SELECT, NULL, false, false },
  { BUTTON_ID_DOWN, NULL, false, false },
};

static void prv_short_press(ButtonId id) {
  switch (id) {
    case BUTTON_ID_BACK:
      prv_action_page(false);
      break;
    case BUTTON_ID_UP:
      prv_action_page(s_swap_buttons);
      break;
    case BUTTON_ID_DOWN:
      prv_action_page(!s_swap_buttons);
      break;
    case BUTTON_ID_SELECT:
      if (s_have_data && s_conn == CONN_OK && !s_reader) {
        prv_action_open();
      } else {
        prv_action_page(true);
      }
      break;
    default:
      break;
  }
}

static void prv_hold(ButtonId id) {
  switch (id) {
    case BUTTON_ID_UP:
      prv_action_chapter(s_swap_buttons);
      break;
    case BUTTON_ID_DOWN:
      prv_action_chapter(!s_swap_buttons);
      break;
    case BUTTON_ID_SELECT:
      prv_action_light();
      break;
    default:
      break;
  }
}

static void prv_hold_timer_cb(void *context) {
  ButtonState *b = (ButtonState *)context;
  b->timer = NULL;
  if (b->down) {
    b->held = true;
    prv_hold(b->id);
  }
}

static void prv_raw_down(ClickRecognizerRef recognizer, void *context) {
  ButtonState *b = (ButtonState *)context;
  b->down = true;
  b->held = false;
  if (b->timer) {
    app_timer_reschedule(b->timer, LONG_PRESS_MS);
  } else {
    b->timer = app_timer_register(LONG_PRESS_MS, prv_hold_timer_cb, b);
  }
}

static void prv_raw_up(ClickRecognizerRef recognizer, void *context) {
  ButtonState *b = (ButtonState *)context;
  if (!b->down) {
    return;
  }
  b->down = false;
  if (b->timer) {
    app_timer_cancel(b->timer);
    b->timer = NULL;
  }
  if (!b->held) {
    prv_short_press(b->id);
  }
}

/*
 * BACK is special: the firmware refuses raw and long-click handlers on BACK for
 * installed apps (the system itself force-quits after 1.5 s).
 */
static AppTimer *s_back_timer = NULL;
static bool s_back_down = false;

static void prv_back_exit_cb(void *context) {
  s_back_timer = NULL;
  if (s_back_down) {
    window_stack_pop_all(false); /* held 0.5 s: leave the app */
  }
}

/*
 * Repeating single click on BACK fires on *press* (that is allowed for apps),
 * so we can start our own 0.5 s exit timer. The release is reported by the
 * multi-click recognizer below; a short press turns the page there.
 */
static void prv_back_press(ClickRecognizerRef recognizer, void *context) {
  if (click_number_of_clicks_counted(recognizer) > 1) {
    return; /* auto-repeat while held */
  }
  s_back_down = true;
  if (s_back_timer) {
    app_timer_reschedule(s_back_timer, BACK_EXIT_MS);
  } else {
    s_back_timer = app_timer_register(BACK_EXIT_MS, prv_back_exit_cb, NULL);
  }
}

static void prv_back_release(ClickRecognizerRef recognizer, void *context) {
  s_back_down = false;
  if (s_back_timer) {
    app_timer_cancel(s_back_timer);
    s_back_timer = NULL;
  }
  prv_short_press(BUTTON_ID_BACK);
}

static void prv_click_config_provider(void *context) {
  for (int i = 0; i < 3; i++) { /* UP, SELECT, DOWN */
    window_raw_click_subscribe(s_buttons[i].id, prv_raw_down, prv_raw_up, &s_buttons[i]);
  }
  window_single_repeating_click_subscribe(BUTTON_ID_BACK, 1000, prv_back_press);
  window_multi_click_subscribe(BUTTON_ID_BACK, 1, 1, 0, false, prv_back_release);
}

/* ---------------------------------------------------------------------------
 * Gestures (accelerometer data service)
 * ------------------------------------------------------------------------- */
static bool prv_gesture_cooldown(uint64_t now) {
  return now - s_last_flick_ms < FLICK_DEBOUNCE_MS;
}

static void prv_gesture_fire(uint64_t now) {
  s_last_flick_ms = now;
  prv_action_page(true);
}

/* Signed difference between two TRIG angles, wrapped to +-half a turn */
static int32_t prv_angle_diff(int32_t a, int32_t b) {
  int32_t d = (a - b) % TRIG_MAX_ANGLE;
  if (d > TRIG_MAX_ANGLE / 2) d -= TRIG_MAX_ANGLE;
  if (d < -TRIG_MAX_ANGLE / 2) d += TRIG_MAX_ANGLE;
  return d;
}

/*
 * Wrist turn: rotating the forearm moves gravity between the watch's Z axis
 * (screen) and X axis (3-9 o'clock); Y runs along the arm. We track the roll
 * angle in the X/Z plane and fire when it changes by the sensitivity's angle
 * within ~0.6 s. Slow drifts (changing reading position) never get that fast, and
 * samples with the arm pointing up/down (little gravity in X/Z) are ignored.
 * After firing, the arm must come to rest again before the next turn counts,
 * so turning back does not turn a second page.
 */
static void prv_turn_sample(const AccelData *a, uint64_t now) {
  int32_t x = a->x, z = a->z;
  if (x * x + z * z < TURN_MIN_XZ * TURN_MIN_XZ) {
    s_turn_count = 0;  /* roll is meaningless here: restart history */
    return;
  }
  int32_t ang = atan2_lookup((int16_t)x, (int16_t)(-z));

  if (s_turn_count < TURN_WINDOW) {
    s_turn_hist[s_turn_count++] = ang;
  } else {
    memmove(s_turn_hist, s_turn_hist + 1, sizeof(int32_t) * (TURN_WINDOW - 1));
    s_turn_hist[TURN_WINDOW - 1] = ang;
  }

  int32_t max_dev = 0;
  for (int i = 0; i < s_turn_count - 1; i++) {
    int32_t d = prv_angle_diff(ang, s_turn_hist[i]);
    if (d < 0) d = -d;
    if (d > max_dev) max_dev = d;
  }

  static const int32_t angles[5] = { 70, 58, 48, 40, 32 };
  int sens = s_turn_sens < 1 ? 1 : (s_turn_sens > 5 ? 5 : s_turn_sens);
  const int32_t fire = TRIG_MAX_ANGLE * angles[sens - 1] / 360;
  const int32_t rest = fire / 2;

  if (!s_turn_armed) {
    /* re-arm once the whole window is steady again and the cooldown passed */
    if (s_turn_count == TURN_WINDOW && max_dev < rest && !prv_gesture_cooldown(now)) {
      s_turn_armed = true;
    }
    return;
  }
  if (max_dev >= fire && !prv_gesture_cooldown(now)) {
    s_turn_armed = false;
    prv_gesture_fire(now);
  }
}

/*
 * Shake: two strong acceleration peaks (well above 1 g) within 0.6 s.
 * Sensitivity 1..5 sets the peak threshold.
 */
static void prv_shake_sample(const AccelData *a, uint64_t now) {
  static const int32_t thresholds[5] = { 2600, 2200, 1900, 1650, 1400 };
  int sens = s_shake_sens < 1 ? 1 : (s_shake_sens > 5 ? 5 : s_shake_sens);
  int32_t thr = thresholds[sens - 1];
  int32_t m2 = (int32_t)a->x * a->x + (int32_t)a->y * a->y + (int32_t)a->z * a->z;
  if (m2 < thr * thr || prv_gesture_cooldown(now)) {
    return;
  }
  uint64_t since = now - s_shake_peak_ms;
  if (since >= 80 && since <= 600) {
    s_shake_peak_ms = 0;
    prv_gesture_fire(now);
  } else if (since > 600) {
    s_shake_peak_ms = now;
  }
}

static void prv_accel_handler(AccelData *data, uint32_t num_samples) {
  uint64_t now = prv_now_ms();
  for (uint32_t i = 0; i < num_samples; i++) {
    if (data[i].did_vibrate) {
      continue;  /* our own vibration would look like a shake */
    }
    /* spread the batch over time so the timing checks stay sane */
    uint64_t t = now - (uint64_t)(num_samples - 1 - i) * (1000 / 25);
    if (s_gesture_mode == GESTURE_TURN) {
      prv_turn_sample(&data[i], t);
    } else if (s_gesture_mode == GESTURE_SHAKE) {
      prv_shake_sample(&data[i], t);
    }
  }
}

static void prv_update_flick_subscription(void) {
  bool want = s_gesture_mode != GESTURE_OFF;
  if (want && !s_accel_subscribed) {
    s_last_flick_ms = prv_now_ms(); /* ignore movement right after enabling */
    s_turn_count = 0;
    s_turn_armed = false;
    s_shake_peak_ms = 0;
    accel_data_service_subscribe(ACC_BATCH, prv_accel_handler);
    accel_service_set_sampling_rate(ACC_HZ);
    s_accel_subscribed = true;
  } else if (!want && s_accel_subscribed) {
    accel_data_service_unsubscribe();
    s_accel_subscribed = false;
  }
}

/* ---------------------------------------------------------------------------
 * Settings
 * ------------------------------------------------------------------------- */
static void prv_load_settings(void) {
  s_vibrate_ok = persist_exists(PKEY_VIBRATE_OK) ? persist_read_bool(PKEY_VIBRATE_OK) : false;
  if (persist_exists(PKEY_GESTURE_MODE)) {
    s_gesture_mode = persist_read_int(PKEY_GESTURE_MODE);
  } else if (persist_exists(PKEY_WRIST_FLICK) && persist_read_bool(PKEY_WRIST_FLICK)) {
    s_gesture_mode = GESTURE_TURN; /* old "wrist flick" toggle was on */
  }
  if (persist_exists(PKEY_TURN_SENS)) {
    s_turn_sens = persist_read_int(PKEY_TURN_SENS);
  }
  if (persist_exists(PKEY_SHAKE_SENS)) {
    s_shake_sens = persist_read_int(PKEY_SHAKE_SENS);
  }
  s_swap_buttons = persist_exists(PKEY_SWAP_BUTTONS) ? persist_read_bool(PKEY_SWAP_BUTTONS) : false;
}

/* Returns true if the message contained at least one setting */
static bool prv_handle_settings(DictionaryIterator *iter) {
  bool any = false;
  Tuple *t;

  t = dict_find(iter, MESSAGE_KEY_VibrateOnSuccess);
  if (t) {
    s_vibrate_ok = prv_tuple_int(t) != 0;
    persist_write_bool(PKEY_VIBRATE_OK, s_vibrate_ok);
    any = true;
  }
  t = dict_find(iter, MESSAGE_KEY_GestureMode);
  if (t) {
    int m = prv_tuple_int(t);
    s_gesture_mode = (m == GESTURE_TURN || m == GESTURE_SHAKE) ? m : GESTURE_OFF;
    persist_write_int(PKEY_GESTURE_MODE, s_gesture_mode);
    prv_update_flick_subscription();
    any = true;
  }
  t = dict_find(iter, MESSAGE_KEY_TurnSensitivity);
  if (t) {
    s_turn_sens = prv_tuple_int(t);
    persist_write_int(PKEY_TURN_SENS, s_turn_sens);
    any = true;
  }
  t = dict_find(iter, MESSAGE_KEY_ShakeSensitivity);
  if (t) {
    s_shake_sens = prv_tuple_int(t);
    persist_write_int(PKEY_SHAKE_SENS, s_shake_sens);
    any = true;
  }
  t = dict_find(iter, MESSAGE_KEY_SwapButtons);
  if (t) {
    s_swap_buttons = prv_tuple_int(t) != 0;
    persist_write_bool(PKEY_SWAP_BUTTONS, s_swap_buttons);
    any = true;
  }
  return any;
}

/* ---------------------------------------------------------------------------
 * AppMessage callbacks
 * ------------------------------------------------------------------------- */
static void prv_handle_response(DictionaryIterator *iter, Tuple *t_ok) {
  bool ok = prv_tuple_int(t_ok) != 0;

  Tuple *t_seq = dict_find(iter, MESSAGE_KEY_SEQ);
  uint32_t seq = t_seq ? (uint32_t)prv_tuple_int(t_seq) : 0;
  Tuple *t_cmd = dict_find(iter, MESSAGE_KEY_CMD);
  int cmd = t_cmd ? (int)prv_tuple_int(t_cmd) : CMD_STATUS;
  bool user_cmd = (cmd != CMD_STATUS);

  /* Final = this answer covers the newest user command, so the real page
   * number may replace the optimistic one. */
  bool final = (seq >= s_latest_user_seq);
  prv_mark_acked(seq);

  Tuple *t_reader = dict_find(iter, MESSAGE_KEY_READER);
  Tuple *t_err = dict_find(iter, MESSAGE_KEY_ERR);

  if (!ok && !t_reader) {
    /* reader not reachable / not configured (no data from the e-reader) */
    s_conn = CONN_ERROR;
    if (t_err && t_err->type == TUPLE_CSTRING) {
      prv_copy_str(s_err_buf, sizeof(s_err_buf), t_err->value->cstring);
    } else {
      prv_copy_str(s_err_buf, sizeof(s_err_buf), "Reader unreachable");
    }
    if (final) {
      s_display_page = s_page;
    }
    if (user_cmd) {
      prv_vibe_error();
    }
    prv_render();
    return;
  }

  /* We got an answer from the e-reader */
  s_conn = CONN_OK;
  s_have_data = true;
  s_err_buf[0] = '\0';
  s_reader = t_reader ? (prv_tuple_int(t_reader) != 0) : true;

  Tuple *t;
  t = dict_find(iter, MESSAGE_KEY_PAGE);
  if (t) {
    s_page = (int)prv_tuple_int(t);
    s_have_page = true;
  } else if (!s_reader) {
    s_have_page = false;
  }
  t = dict_find(iter, MESSAGE_KEY_TOTAL);
  if (t) s_total = (int)prv_tuple_int(t);
  t = dict_find(iter, MESSAGE_KEY_PCT);
  if (t) s_pct = (int)prv_tuple_int(t);
  if (s_pct < 0) s_pct = 0;
  if (s_pct > 100) s_pct = 100;
  t = dict_find(iter, MESSAGE_KEY_BAT);
  if (t) s_bat = (int)prv_tuple_int(t);
  t = dict_find(iter, MESSAGE_KEY_LIGHT);
  if (t) s_light = prv_tuple_int(t) != 0;

  /* Optional fields: on a successful answer a missing field means "unknown" */
  t = dict_find(iter, MESSAGE_KEY_LEFT);
  if (t) {
    s_left = (int)prv_tuple_int(t);
  } else if (ok) {
    s_left = -1;
  }
  t = dict_find(iter, MESSAGE_KEY_CHAPTER);
  if (t && t->type == TUPLE_CSTRING) {
    prv_copy_str(s_chapter_buf, sizeof(s_chapter_buf), t->value->cstring);
  } else if (ok) {
    s_chapter_buf[0] = '\0';
  }
  t = dict_find(iter, MESSAGE_KEY_TITLE);
  if (t && t->type == TUPLE_CSTRING) {
    prv_copy_str(s_title_buf, sizeof(s_title_buf), t->value->cstring);
  } else if (ok) {
    s_title_buf[0] = '\0';
  }

  if (final || !prv_is_pending()) {
    s_display_page = s_page;
  }

  if (ok) {
    if (user_cmd) {
      prv_vibe_success();
    }
    if (cmd == CMD_LIGHT) {
      prv_show_toast(s_light ? "Light on" : "Light off");
      return; /* prv_show_toast already rendered */
    }
  } else {
    if (user_cmd) {
      prv_vibe_error();
      if (s_reader) {
        /* Reader open but the command failed: show the reason briefly */
        prv_show_toast((t_err && t_err->type == TUPLE_CSTRING) ? t_err->value->cstring
                                                                : "Failed");
        return;
      }
    }
  }
  prv_render();
}

static void prv_inbox_received(DictionaryIterator *iter, void *context) {
  bool settings = prv_handle_settings(iter);

  Tuple *t_ok = dict_find(iter, MESSAGE_KEY_OK);
  if (t_ok) {
    prv_handle_response(iter, t_ok);
  } else if (settings) {
    prv_render();
  }
}

static void prv_inbox_dropped(AppMessageResult reason, void *context) {
  APP_LOG(APP_LOG_LEVEL_WARNING, "inbox dropped: %d", (int)reason);
}

static void prv_outbox_sent(DictionaryIterator *iter, void *context) {
  if (!s_in_flight) {
    return;
  }
  s_in_flight = false;
  s_retries = 0;
  prv_pump();
}

static void prv_outbox_failed(DictionaryIterator *iter, AppMessageResult reason, void *context) {
  APP_LOG(APP_LOG_LEVEL_WARNING, "outbox failed: %d", (int)reason);
  if (!s_in_flight) {
    return;
  }
  prv_send_failed();
}

/* ---------------------------------------------------------------------------
 * Periodic refresh & phone connection
 * ------------------------------------------------------------------------- */
static void prv_refresh_timer_cb(void *context) {
  s_refresh_timer = app_timer_register(REFRESH_MS, prv_refresh_timer_cb, NULL);
  if (s_phone_connected && !s_in_flight && s_queue_count == 0) {
    prv_enqueue(CMD_STATUS);
  }
}

static void prv_app_connection_handler(bool connected) {
  s_phone_connected = connected;
  if (connected) {
    prv_enqueue(CMD_STATUS);
  }
  prv_render();
}

/* ---------------------------------------------------------------------------
 * Window
 * ------------------------------------------------------------------------- */
static TextLayer *prv_make_text(Layer *root, GRect frame, GFont font, GTextAlignment align) {
  TextLayer *tl = text_layer_create(frame);
  text_layer_set_background_color(tl, GColorClear);
  text_layer_set_text_color(tl, GColorBlack);
  text_layer_set_font(tl, font);
  text_layer_set_text_alignment(tl, align);
  text_layer_set_overflow_mode(tl, GTextOverflowModeTrailingEllipsis);
  text_layer_set_text(tl, "");
  layer_add_child(root, text_layer_get_layer(tl));
  return tl;
}

static void prv_window_load(Window *window) {
  Layer *root = window_get_root_layer(window);
  GRect bounds = layer_get_bounds(root);
  int w = bounds.size.w;
  int h = bounds.size.h;

  s_large_layout = (h >= 200 && w >= 180); /* emery 200x228, gabbro 260x260 */

  int inset_x = PBL_IF_ROUND_ELSE(w / 8, s_large_layout ? 8 : 5);
  int cw = w - 2 * inset_x;
  int y = PBL_IF_ROUND_ELSE(h / 12, s_large_layout ? 4 : 2);

  s_font_top = fonts_get_system_font(s_large_layout ? FONT_KEY_GOTHIC_18_BOLD : FONT_KEY_GOTHIC_14_BOLD);
  GFont f_small = fonts_get_system_font(s_large_layout ? FONT_KEY_GOTHIC_18 : FONT_KEY_GOTHIC_14);
  GFont f_chapter = fonts_get_system_font(s_large_layout ? FONT_KEY_GOTHIC_24_BOLD : FONT_KEY_GOTHIC_18_BOLD);
  GFont f_page = fonts_get_system_font(s_large_layout ? FONT_KEY_LECO_42_NUMBERS : FONT_KEY_LECO_32_BOLD_NUMBERS);

  int top_h = s_large_layout ? 20 : 16;
  int small_h = s_large_layout ? 22 : 17;
  int page_h = s_large_layout ? 46 : 36;
  int chapter_h = s_large_layout ? 56 : 42;
  int bar_h = s_large_layout ? 6 : 5;

  /* Top bar */
  s_top_layer = layer_create(GRect(inset_x, y, cw, top_h));
  layer_set_update_proc(s_top_layer, prv_top_update_proc);
  layer_add_child(root, s_top_layer);
  y += top_h + (s_large_layout ? 20 : 6);

  /* Page number */
  s_page_layer = prv_make_text(root, GRect(inset_x, y - (s_large_layout ? 6 : 4), cw, page_h + 6),
                               f_page, GTextAlignmentCenter);
  y += page_h;

  /* "of 152 · 28%" */
  s_total_layer = prv_make_text(root, GRect(inset_x, y - 4, cw, small_h + 4), f_small,
                                GTextAlignmentCenter);
  text_layer_set_text_color(s_total_layer, PBL_IF_COLOR_ELSE(GColorDarkGray, GColorBlack));
  y += small_h + (s_large_layout ? 6 : 2);

  /* Progress bar */
  int bar_inset = PBL_IF_ROUND_ELSE(12, s_large_layout ? 10 : 8);
  s_bar_layer = layer_create(GRect(inset_x + bar_inset, y, cw - 2 * bar_inset, bar_h));
  layer_set_update_proc(s_bar_layer, prv_bar_update_proc);
  layer_add_child(root, s_bar_layer);
  y += bar_h + (s_large_layout ? 16 : 6);

  /* Chapter (2 lines) */
  s_chapter_layer = prv_make_text(root, GRect(inset_x, y, cw, chapter_h), f_chapter,
                                  GTextAlignmentCenter);
  y += chapter_h;

  /* Pages left in chapter / hints / toasts */
  s_left_layer = prv_make_text(root, GRect(inset_x, y, cw, small_h), f_small,
                               GTextAlignmentCenter);
  text_layer_set_text_color(s_left_layer, PBL_IF_COLOR_ELSE(GColorDarkGray, GColorBlack));

#if defined(PBL_ROUND)
  text_layer_enable_screen_text_flow_and_paging(s_chapter_layer, 2);
#endif

  prv_update_time();
  prv_render();
}

static void prv_window_unload(Window *window) {
  layer_destroy(s_top_layer);
  s_top_layer = NULL;
  text_layer_destroy(s_page_layer);
  s_page_layer = NULL;
  text_layer_destroy(s_total_layer);
  s_total_layer = NULL;
  layer_destroy(s_bar_layer);
  s_bar_layer = NULL;
  text_layer_destroy(s_chapter_layer);
  s_chapter_layer = NULL;
  text_layer_destroy(s_left_layer);
  s_left_layer = NULL;
}

/* ---------------------------------------------------------------------------
 * App lifecycle
 * ------------------------------------------------------------------------- */
static void prv_init(void) {
  prv_load_settings();

  s_window = window_create();
  window_set_background_color(s_window, GColorWhite);
  window_set_click_config_provider(s_window, prv_click_config_provider);
  window_set_window_handlers(s_window, (WindowHandlers) {
    .load = prv_window_load,
    .unload = prv_window_unload,
  });
  window_stack_push(s_window, true);

  app_message_register_inbox_received(prv_inbox_received);
  app_message_register_inbox_dropped(prv_inbox_dropped);
  app_message_register_outbox_sent(prv_outbox_sent);
  app_message_register_outbox_failed(prv_outbox_failed);
  app_message_open(INBOX_SIZE, OUTBOX_SIZE);

  s_phone_connected = connection_service_peek_pebble_app_connection();
  connection_service_subscribe((ConnectionHandlers) {
    .pebble_app_connection_handler = prv_app_connection_handler,
  });

  prv_update_flick_subscription();
  tick_timer_service_subscribe(MINUTE_UNIT, prv_tick_handler);

  /* Fill the screen right away (the phone also pushes a status when its JS is ready) */
  prv_enqueue(CMD_STATUS);
  s_refresh_timer = app_timer_register(REFRESH_MS, prv_refresh_timer_cb, NULL);

  prv_render();
}

static void prv_deinit(void) {
  if (s_refresh_timer) app_timer_cancel(s_refresh_timer);
  if (s_retry_timer) app_timer_cancel(s_retry_timer);
  if (s_pending_timer) app_timer_cancel(s_pending_timer);
  if (s_toast_timer) app_timer_cancel(s_toast_timer);
  if (s_back_timer) app_timer_cancel(s_back_timer);
  s_refresh_timer = s_retry_timer = s_pending_timer = s_toast_timer = s_back_timer = NULL;
  for (int i = 0; i < 3; i++) {
    if (s_buttons[i].timer) {
      app_timer_cancel(s_buttons[i].timer);
      s_buttons[i].timer = NULL;
    }
  }

  if (s_accel_subscribed) {
    accel_data_service_unsubscribe();
    s_accel_subscribed = false;
  }
  tick_timer_service_unsubscribe();
  connection_service_unsubscribe();
  app_message_deregister_callbacks();
  window_destroy(s_window);
}

int main(void) {
  prv_init();
  app_event_loop();
  prv_deinit();
}
