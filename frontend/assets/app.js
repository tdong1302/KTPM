import { ApiClient } from "./api.js";
import { AuthSession } from "./auth.js";
import { eventCovers } from "./event-covers.js";
import {
  dateParts,
  element,
  emptyState,
  formatDate,
  formatNumber,
  initials,
  loadingState,
  notify,
  setFormMessage,
  statusBadge,
  withPending,
} from "./ui.js";

const select = (selector, root = document) => root.querySelector(selector);
const selectAll = (selector, root = document) => [...root.querySelectorAll(selector)];
const RESERVATION_STORAGE_PREFIX = "eventhub.reservation-ids.";
const RESERVATION_STORAGE_LIMIT = 20;

const state = {
  events: [],
  eventPage: 1,
  eventTotalPages: 1,
  eventSize: 6,
  eventQuery: {},
  bookings: [],
  bookingPage: 1,
  bookingTotalPages: 1,
  reservations: [],
  reservationLoadError: "",
  organizerEvents: [],
  organizerPage: 1,
  organizerTotalPages: 1,
  organizerStatus: "",
  editingEvent: null,
};

let session;
let reservationTimer;
const api = new ApiClient({
  onUnauthorized: () => {
    session?.clear();
    notify("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", "error");
    showAuthTab("login");
    showView("auth");
  },
});

session = new AuthSession(api, updateAuthenticationUI);

const eventGrid = select("#event-grid");
const bookingList = select("#booking-list");
const reservationList = select("#reservation-list");
const organizerEventList = select("#organizer-event-list");
const eventDialog = select("#event-dialog");
const eventDialogContent = select("#event-dialog-content");
const eventEditDialog = select("#event-edit-dialog");
const eventEditForm = select("#event-edit-form");
const bookingDialog = select("#booking-dialog");
const bookingDialogContent = select("#booking-dialog-content");

function showView(name) {
  if (name === "bookings" && session.user?.role !== "USER") {
    name = session.user ? "events" : "auth";
  }
  if (name === "organizer" && session.user?.role !== "ORGANIZER") {
    name = session.user ? "events" : "auth";
  }

  selectAll("[data-view-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.viewPanel !== name;
  });
  selectAll("[data-view]").forEach((button) => {
    const active = button.dataset.view === name;
    button.classList.toggle("is-active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });

  if (name === "bookings") loadAccountActivity();
  if (name === "organizer") loadOrganizerEvents();
  select("#main-content").focus({ preventScroll: true });
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function updateAuthenticationUI(user) {
  const loggedIn = Boolean(user);
  select("#account-summary").hidden = !loggedIn;
  select("#auth-open-button").hidden = loggedIn;
  select("#logout-button").hidden = !loggedIn;
  select("#hero-auth-button").textContent = {
    ORGANIZER: "Quản lý sự kiện",
    USER: "Vé của tôi",
  }[user?.role] ?? "Tạo tài khoản";
  selectAll("[data-user-only]").forEach((item) => {
    item.hidden = user?.role !== "USER";
  });
  selectAll("[data-organizer-only]").forEach((item) => {
    item.hidden = user?.role !== "ORGANIZER";
  });

  if (user) {
    select("#account-name").textContent = user.full_name;
    select("#account-role").textContent = user.role === "ORGANIZER" ? "Nhà tổ chức" : "Người tham dự";
    select("#account-avatar").textContent = initials(user.full_name);
  } else {
    state.bookings = [];
    state.reservations = [];
    state.reservationLoadError = "";
    state.organizerEvents = [];
    state.organizerPage = 1;
    state.organizerTotalPages = 1;
    state.organizerStatus = "";
    select("#organizer-status-filter").value = "";
    select("#organizer-summary").textContent = "";
    renderBookings();
    renderReservations();
    renderOrganizerEvents();
  }
}

function showAuthTab(name) {
  const isLogin = name === "login";
  select("#login-panel").hidden = !isLogin;
  select("#register-panel").hidden = isLogin;
  select("#login-tab").classList.toggle("is-active", isLogin);
  select("#register-tab").classList.toggle("is-active", !isLogin);
  select("#login-tab").setAttribute("aria-selected", String(isLogin));
  select("#register-tab").setAttribute("aria-selected", String(!isLogin));
  window.setTimeout(() => {
    select(isLogin ? "#login-email" : "#register-name").focus();
  }, 0);
}

function reservationStorageKey() {
  if (session.user?.role !== "USER") return "";
  return `${RESERVATION_STORAGE_PREFIX}${session.user.id}`;
}

function readReservationIds() {
  const key = reservationStorageKey();
  if (!key) return [];
  try {
    const stored = JSON.parse(sessionStorage.getItem(key) || "[]");
    if (!Array.isArray(stored)) return [];
    return [...new Set(stored)]
      .map(Number)
      .filter((id) => Number.isInteger(id) && id > 0)
      .slice(0, RESERVATION_STORAGE_LIMIT);
  } catch (_error) {
    return [];
  }
}

function writeReservationIds(ids) {
  const key = reservationStorageKey();
  if (!key) return;
  try {
    const normalized = [...new Set(ids)]
      .map(Number)
      .filter((id) => Number.isInteger(id) && id > 0)
      .slice(0, RESERVATION_STORAGE_LIMIT);
    sessionStorage.setItem(key, JSON.stringify(normalized));
  } catch (_error) {
    // The current page still shows the server response when storage is unavailable.
  }
}

function rememberReservationId(reservationId) {
  writeReservationIds([reservationId, ...readReservationIds()]);
}

function reservationCountdown(expiresAt) {
  const remainingSeconds = Math.max(
    0,
    Math.ceil((new Date(expiresAt).getTime() - Date.now()) / 1000),
  );
  if (remainingSeconds <= 0) {
    return "Đã tới hạn giữ chỗ; hãy kiểm tra lại trạng thái máy chủ.";
  }
  const minutes = Math.floor(remainingSeconds / 60);
  const seconds = remainingSeconds % 60;
  return `Còn khoảng ${minutes}:${String(seconds).padStart(2, "0")} để xác nhận (theo đồng hồ thiết bị).`;
}

function eventCover(event, className) {
  const cover = eventCovers.get(event.title);
  if (!cover) return null;

  const image = element("img", {
    className,
    attrs: {
      src: new URL(`./event-covers/${cover}.webp`, import.meta.url).href,
      alt: "",
      loading: "lazy",
      decoding: "async",
    },
  });
  image.addEventListener("error", () => image.remove(), { once: true });
  return image;
}

function eventCard(event) {
  const parts = dateParts(event.start_time);
  const soldOut = event.available_tickets === 0;
  const detailButton = element("button", {
    className: "button button-secondary button-small",
    text: "Xem chi tiết",
    attrs: { type: "button", "aria-label": `Xem chi tiết ${event.title}` },
    dataset: { eventId: event.id },
  });

  return element("article", { className: "event-card" }, [
    element("div", { className: "event-card-accent" }, [
      eventCover(event, "event-card-image"),
      element("div", { className: "event-date-block" }, [
        element("strong", { text: parts.day }),
        element("small", { text: parts.month }),
      ]),
      statusBadge(event.status, { soldOut }),
    ]),
    element("div", { className: "event-card-body" }, [
      element("p", { className: "event-category", text: event.category }),
      element("h3", { text: event.title }),
      element("p", {
        className: "event-location",
        text: `${event.city} · ${event.location}`,
      }),
      element("div", { className: "event-card-footer" }, [
        element("div", {}, [
          element("span", { className: "price-label", text: "Giá mỗi vé" }),
          element("strong", {
            className: "price-value",
            text: Number(event.price) === 0 ? "Miễn phí" : formatNumber(event.price),
          }),
        ]),
        element("div", {}, [
          element("span", { className: "ticket-label", text: "Còn lại" }),
          element("strong", {
            className: "ticket-value",
            text: `${event.available_tickets}/${event.total_tickets} vé`,
          }),
        ]),
        detailButton,
      ]),
    ]),
  ]);
}

function renderEvents() {
  eventGrid.replaceChildren();
  eventGrid.setAttribute("aria-busy", "false");
  if (!state.events.length) {
    eventGrid.append(
      emptyState("Chưa có sự kiện phù hợp", "Hãy thử thay đổi từ khóa hoặc bộ lọc hiện tại."),
    );
  } else {
    eventGrid.append(...state.events.map(eventCard));
  }

  select("#events-summary").textContent = state.events.length
    ? `Hiển thị ${state.events.length} sự kiện trong trang này.`
    : "Không tìm thấy sự kiện đang mở phù hợp.";
  select("#events-page-label").textContent = `Trang ${state.eventPage} / ${state.eventTotalPages}`;
  select("#events-previous").disabled = state.eventPage <= 1;
  select("#events-next").disabled = state.eventPage >= state.eventTotalPages;
}

async function loadEvents() {
  eventGrid.setAttribute("aria-busy", "true");
  eventGrid.replaceChildren(loadingState("Đang tìm sự kiện phù hợp…"));
  try {
    const result = await api.get("/api/events", {
      query: {
        ...state.eventQuery,
        page: state.eventPage,
        size: state.eventSize,
      },
    });
    state.events = result.items;
    state.eventPage = result.page;
    state.eventTotalPages = Math.max(1, result.total_pages);
    renderEvents();
    select("#events-summary").textContent = `${result.total} sự kiện phù hợp · Trang ${result.page}/${Math.max(1, result.total_pages)}`;
  } catch (error) {
    eventGrid.setAttribute("aria-busy", "false");
    eventGrid.replaceChildren(
      emptyState("Không thể tải sự kiện", error.message || "Vui lòng thử lại sau."),
    );
    notify(error.message, "error");
  }
}

function detailItem(label, value) {
  return element("div", { className: "detail-item" }, [
    element("span", { text: label }),
    element("strong", { text: value }),
  ]);
}

function renderEventDetail(event) {
  const soldOut = event.available_tickets === 0;
  const content = element("div", { className: "detail-content" }, [
    statusBadge(event.status, { soldOut }),
    element("h2", { text: event.title }),
    element("p", { className: "event-category", text: event.category }),
    eventCover(event, "event-detail-image"),
    element("p", { className: "detail-description", text: event.description || "Chưa có mô tả." }),
    element("div", { className: "detail-grid" }, [
      detailItem("Thời gian", formatDate(event.start_time)),
      detailItem("Kết thúc", formatDate(event.end_time)),
      detailItem("Địa điểm", `${event.city} · ${event.location}`),
      detailItem("Giá mỗi vé", formatNumber(event.price)),
      detailItem("Vé còn lại", `${event.available_tickets}/${event.total_tickets}`),
      detailItem("Mã sự kiện", `#${event.id}`),
    ]),
  ]);

  if (!session.user) {
    const prompt = element("div", { className: "auth-prompt" }, [
      element("p", { text: "Đăng nhập bằng tài khoản người tham dự để đặt vé." }),
      element("button", {
        className: "button button-primary",
        text: "Đăng nhập để đặt vé",
        attrs: { type: "button" },
      }),
    ]);
    select("button", prompt).addEventListener("click", () => {
      eventDialog.close();
      showAuthTab("login");
      showView("auth");
    });
    content.append(prompt);
  } else if (session.user.role === "USER" && event.status === "PUBLISHED" && !soldOut) {
    const form = element("form", { className: "booking-form" }, [
      element("div", { className: "field" }, [
        element("label", { text: "Số lượng vé", attrs: { for: "booking-quantity" } }),
        element("input", {
          attrs: {
            id: "booking-quantity",
            name: "quantity",
            type: "number",
            min: 1,
            max: Math.min(10, event.available_tickets),
            value: 1,
            required: "",
          },
        }),
      ]),
      element("div", { className: "ticket-action-buttons" }, [
        element("button", {
          className: "button button-primary",
          text: "Đặt vé ngay",
          attrs: { type: "submit", "data-ticket-mutation": "" },
        }),
        element("button", {
          className: "button button-secondary",
          text: "Giữ chỗ 10 phút",
          attrs: { type: "button", "data-ticket-mutation": "" },
          dataset: { reserveEvent: event.id },
        }),
      ]),
      element("p", {
        className: "form-message",
        attrs: { "data-form-message": "", "aria-live": "polite" },
      }),
    ]);
    form.addEventListener("submit", (submitEvent) => bookEvent(submitEvent, event));
    select("[data-reserve-event]", form).addEventListener("click", () => {
      if (form.reportValidity()) reserveEvent(form, event);
    });
    content.append(form);
  } else if (session.user.role === "USER" && soldOut) {
    content.append(
      element("p", {
        className: "availability-message",
        text: "Sự kiện đã hết vé. Bạn chưa thể đặt vé hoặc giữ chỗ lúc này.",
        attrs: { role: "status" },
      }),
    );
  }

  eventDialogContent.replaceChildren(content);
}

async function openEvent(eventId) {
  eventDialogContent.replaceChildren(loadingState("Đang tải chi tiết sự kiện…"));
  if (!eventDialog.open) eventDialog.showModal();
  try {
    const event = await api.get(`/api/events/${eventId}`, { auth: Boolean(session.user) });
    renderEventDetail(event);
  } catch (error) {
    eventDialogContent.replaceChildren(emptyState("Không thể mở sự kiện", error.message));
  }
}

async function bookEvent(submitEvent, event) {
  submitEvent.preventDefault();
  const form = submitEvent.currentTarget;
  await runTicketMutation(form, async () => {
    setFormMessage(form);
    try {
      const quantity = Number(new FormData(form).get("quantity"));
      const booking = await api.post(
        "/api/bookings",
        { event_id: event.id, quantity },
        { auth: true },
      );
      notify(`Đặt ${booking.quantity} vé thành công.`, "success");
      await loadEvents();
      const refreshed = await api.get(`/api/events/${event.id}`, { auth: true });
      renderEventDetail(refreshed);
    } catch (error) {
      setFormMessage(form, error.message);
    }
  });
}

async function runTicketMutation(form, action) {
  if (form.getAttribute("aria-busy") === "true") return;
  const buttons = selectAll("[data-ticket-mutation]", form);
  buttons.forEach((button) => {
    button.disabled = true;
  });
  form.setAttribute("aria-busy", "true");
  try {
    await action();
  } finally {
    buttons.forEach((button) => {
      button.disabled = false;
    });
    form.removeAttribute("aria-busy");
  }
}

async function reserveEvent(form, event) {
  await runTicketMutation(form, async () => {
    setFormMessage(form);
    try {
      const quantity = Number(new FormData(form).get("quantity"));
      const reservation = await api.post(
        "/api/reservations",
        { event_id: event.id, quantity },
        { auth: true },
      );
      rememberReservationId(reservation.id);
      notify(
        `Đã giữ ${reservation.quantity} vé đến ${formatDate(reservation.expires_at)}.`,
        "success",
      );
      await Promise.all([loadEvents(), loadReservations()]);
      const refreshed = await api.get(`/api/events/${event.id}`, { auth: true });
      renderEventDetail(refreshed);
    } catch (error) {
      setFormMessage(form, error.message);
    }
  });
}

function reservationCard(reservation) {
  const actions = element("div", { className: "booking-actions" });
  actions.append(
    element("button", {
      className: "button button-ghost button-small",
      text: "Làm mới",
      attrs: { type: "button" },
      dataset: { reservationAction: "refresh", reservationId: reservation.id },
    }),
  );

  if (reservation.status === "RESERVED") {
    actions.append(
      element("button", {
        className: "button button-primary button-small",
        text: "Xác nhận giữ chỗ",
        attrs: { type: "button" },
        dataset: { reservationAction: "confirm", reservationId: reservation.id },
      }),
      element("button", {
        className: "button button-danger button-small",
        text: "Hủy giữ chỗ",
        attrs: { type: "button" },
        dataset: { reservationAction: "cancel", reservationId: reservation.id },
      }),
    );
  } else if (reservation.status === "CONFIRMED" && reservation.booking_id) {
    actions.append(
      element("button", {
        className: "button button-secondary button-small",
        text: `Xem vé #${reservation.booking_id}`,
        attrs: { type: "button" },
        dataset: { bookingDetail: reservation.booking_id },
      }),
    );
  }

  const expiry = element("div", { className: "booking-stat" }, [
    element("span", { text: "Hết hạn lúc" }),
    element("strong", { text: formatDate(reservation.expires_at) }),
  ]);
  if (reservation.status === "RESERVED") {
    expiry.append(
      element("span", {
        className: "reservation-countdown",
        text: reservationCountdown(reservation.expires_at),
        attrs: { "data-reservation-expiry": reservation.expires_at },
      }),
    );
  }

  return element(
    "article",
    {
      className: "booking-card reservation-card",
      attrs: { "data-reservation-card": reservation.id },
    },
    [
      element("div", {}, [
        element("h3", { text: `Giữ chỗ #${reservation.id}` }),
        element("p", { text: `Sự kiện #${reservation.event_id}` }),
      ]),
      element("div", { className: "booking-stat" }, [
        element("span", { text: "Số lượng" }),
        element("strong", { text: `${reservation.quantity} vé` }),
      ]),
      expiry,
      statusBadge(reservation.status),
      actions,
    ],
  );
}

function updateReservationCountdowns() {
  selectAll("[data-reservation-expiry]", reservationList).forEach((countdown) => {
    countdown.textContent = reservationCountdown(countdown.dataset.reservationExpiry);
  });
}

function renderReservations() {
  window.clearInterval(reservationTimer);
  reservationList.replaceChildren();
  reservationList.setAttribute("aria-busy", "false");
  if (!state.reservations.length) {
    reservationList.append(
      emptyState(
        state.reservationLoadError ? "Không thể tải giữ chỗ" : "Chưa có giữ chỗ trong phiên này",
        state.reservationLoadError ||
          "Mở một sự kiện đang bán vé và chọn “Giữ chỗ 10 phút” để bắt đầu.",
      ),
    );
  } else {
    reservationList.append(...state.reservations.map(reservationCard));
  }
  updateReservationCountdowns();
  if (state.reservations.some((reservation) => reservation.status === "RESERVED")) {
    reservationTimer = window.setInterval(updateReservationCountdowns, 1000);
  }
}

async function loadReservations() {
  if (session.user?.role !== "USER") return;
  const expectedUserId = session.user.id;
  const ids = readReservationIds();
  state.reservationLoadError = "";
  reservationList.setAttribute("aria-busy", "true");
  reservationList.replaceChildren(loadingState("Đang kiểm tra các lượt giữ chỗ…"));

  const reservations = [];
  const retainedIds = [];
  for (const [index, reservationId] of ids.entries()) {
    try {
      reservations.push(
        await api.get(`/api/reservations/${reservationId}`, { auth: true }),
      );
      retainedIds.push(reservationId);
    } catch (error) {
      if (![403, 404].includes(error.status)) {
        state.reservationLoadError = error.message;
        retainedIds.push(...ids.slice(index));
        break;
      }
    }
  }
  if (session.user?.id !== expectedUserId) return;
  writeReservationIds(retainedIds);
  state.reservations = reservations;
  select("#reservations-summary").textContent = state.reservationLoadError
    ? "Một số trạng thái chưa tải được. Không có yêu cầu thay đổi nào được tự động gửi lại."
    : `${reservations.length} lượt giữ chỗ được khôi phục trong phiên trình duyệt này.`;
  renderReservations();
}

async function mutateReservation(action, reservationId, button) {
  const reservation = state.reservations.find((item) => item.id === reservationId);
  if (!reservation) return;
  if (
    action === "cancel" &&
    !window.confirm("Hủy lượt giữ chỗ này và hoàn vé về sự kiện?")
  ) {
    return;
  }

  const card = button.closest("[data-reservation-card]");
  if (card.getAttribute("aria-busy") === "true") return;
  const actionButtons = selectAll("button", card);
  actionButtons.forEach((actionButton) => {
    actionButton.disabled = true;
  });
  card.setAttribute("aria-busy", "true");

  try {
    const updated =
      action === "confirm"
        ? await api.post(`/api/reservations/${reservationId}/confirm`, undefined, { auth: true })
        : await api.delete(`/api/reservations/${reservationId}`, { auth: true });
    rememberReservationId(updated.id);
    notify(
      action === "confirm"
        ? `Đã xác nhận giữ chỗ. Vé #${updated.booking_id} đã xuất hiện bên dưới.`
        : "Đã hủy giữ chỗ và hoàn vé về sự kiện.",
      "success",
    );
    await Promise.all([
      loadReservations(),
      loadEvents(),
      action === "confirm" ? loadBookings() : Promise.resolve(),
    ]);
    if (eventDialog.open) await openEvent(reservation.event_id);
  } catch (error) {
    notify(error.message, "error");
    await loadReservations();
  }
}

async function loadAccountActivity() {
  await Promise.all([loadReservations(), loadBookings()]);
}

function bookingCard(booking) {
  const actions = element("div", { className: "booking-actions" });
  const detailButton = element("button", {
    className: "button button-ghost button-small",
    text: "Chi tiết",
    attrs: { type: "button" },
    dataset: { bookingDetail: booking.id },
  });
  actions.append(detailButton);
  if (booking.status === "CONFIRMED") {
    actions.append(
      element("button", {
        className: "button button-danger button-small",
        text: "Hủy vé",
        attrs: { type: "button" },
        dataset: { bookingCancel: booking.id, eventId: booking.event_id },
      }),
    );
  }

  return element("article", { className: "booking-card" }, [
    element("div", {}, [
      element("h3", { text: booking.event_title }),
      element("p", { text: `Mã đặt vé #${booking.id} · Sự kiện #${booking.event_id}` }),
    ]),
    element("div", { className: "booking-stat" }, [
      element("span", { text: "Số lượng" }),
      element("strong", { text: `${booking.quantity} vé` }),
    ]),
    element("div", { className: "booking-stat" }, [
      element("span", { text: "Tổng giá" }),
      element("strong", { text: formatNumber(booking.total_price) }),
    ]),
    statusBadge(booking.status),
    actions,
  ]);
}

function renderBookings() {
  bookingList.replaceChildren();
  bookingList.setAttribute("aria-busy", "false");
  if (!state.bookings.length) {
    bookingList.append(
      emptyState("Bạn chưa có vé", "Khám phá một sự kiện đang mở và bắt đầu trải nghiệm."),
    );
  } else {
    bookingList.append(...state.bookings.map(bookingCard));
  }
  select("#bookings-page-label").textContent = `Trang ${state.bookingPage} / ${state.bookingTotalPages}`;
  select("#bookings-previous").disabled = state.bookingPage <= 1;
  select("#bookings-next").disabled = state.bookingPage >= state.bookingTotalPages;
}

async function loadBookings() {
  if (session.user?.role !== "USER") return;
  bookingList.setAttribute("aria-busy", "true");
  bookingList.replaceChildren(loadingState("Đang tải vé của bạn…"));
  try {
    const result = await api.get("/api/bookings/me", {
      auth: true,
      query: { page: state.bookingPage, size: 10 },
    });
    state.bookings = result.items;
    state.bookingPage = result.page;
    state.bookingTotalPages = Math.max(1, result.total_pages);
    select("#bookings-summary").textContent = `${result.total} lượt đặt vé trong tài khoản.`;
    renderBookings();
  } catch (error) {
    bookingList.setAttribute("aria-busy", "false");
    bookingList.replaceChildren(emptyState("Không thể tải danh sách vé", error.message));
    notify(error.message, "error");
  }
}

function renderBookingDetail(booking) {
  bookingDialogContent.replaceChildren(
    element("div", { className: "detail-content" }, [
      statusBadge(booking.status),
      element("h2", { text: booking.event_title }),
      element("div", { className: "detail-grid" }, [
        detailItem("Mã đặt vé", `#${booking.id}`),
        detailItem("Mã sự kiện", `#${booking.event_id}`),
        detailItem("Ngày diễn ra", formatDate(booking.event_start_time)),
        detailItem("Ngày đặt", formatDate(booking.created_at)),
        detailItem("Số lượng", `${booking.quantity} vé`),
        detailItem("Giá mỗi vé", formatNumber(booking.unit_price)),
        detailItem("Tổng giá", formatNumber(booking.total_price)),
        detailItem("Ngày hủy", booking.cancelled_at ? formatDate(booking.cancelled_at) : "—"),
      ]),
    ]),
  );
}

async function openBooking(bookingId) {
  bookingDialogContent.replaceChildren(loadingState("Đang tải chi tiết vé…"));
  if (!bookingDialog.open) bookingDialog.showModal();
  try {
    const booking = await api.get(`/api/bookings/${bookingId}`, { auth: true });
    renderBookingDetail(booking);
  } catch (error) {
    bookingDialogContent.replaceChildren(emptyState("Không thể mở vé", error.message));
  }
}

async function cancelBooking(bookingId, eventId, button) {
  if (!window.confirm("Bạn có chắc muốn hủy lượt đặt vé này? Số vé sẽ được hoàn lại.")) return;
  button.disabled = true;
  try {
    await api.delete(`/api/bookings/${bookingId}`, { auth: true });
    notify("Đã hủy vé và hoàn lại tồn kho.", "success");
    await Promise.all([loadBookings(), loadEvents()]);
    if (eventDialog.open) await openEvent(eventId);
  } catch (error) {
    notify(error.message, "error");
    button.disabled = false;
  }
}

function organizerEventCard(event) {
  const actions = element("div", { className: "organizer-actions" });
  actions.append(
    element("button", {
      className: "button button-ghost button-small",
      text: "Xem",
      attrs: { type: "button" },
      dataset: { organizerAction: "view", eventId: event.id },
    }),
  );
  if (event.status === "DRAFT") {
    actions.append(
      element("button", {
        className: "button button-secondary button-small",
        text: "Chỉnh sửa",
        attrs: { type: "button" },
        dataset: { organizerAction: "edit", eventId: event.id },
      }),
      element("button", {
        className: "button button-primary button-small",
        text: "Phát hành",
        attrs: { type: "button" },
        dataset: { organizerAction: "publish", eventId: event.id },
      }),
      element("button", {
        className: "button button-ghost button-small",
        text: "Hủy sự kiện",
        attrs: { type: "button" },
        dataset: { organizerAction: "cancel", eventId: event.id },
      }),
      element("button", {
        className: "button button-danger button-small",
        text: "Xóa bản nháp",
        attrs: { type: "button" },
        dataset: { organizerAction: "delete", eventId: event.id },
      }),
    );
  } else if (event.status === "PUBLISHED") {
    actions.append(
      element("button", {
        className: "button button-danger button-small",
        text: "Hủy sự kiện",
        attrs: { type: "button" },
        dataset: { organizerAction: "cancel", eventId: event.id },
      }),
    );
  }

  return element("article", { className: "organizer-event-card" }, [
    element("header", {}, [
      element("div", {}, [
        element("h3", { text: event.title }),
        element("p", { text: `Mã sự kiện #${event.id}` }),
      ]),
      statusBadge(event.status),
    ]),
    element("div", { className: "organizer-event-facts" }, [
      detailItem("Bắt đầu", formatDate(event.start_time)),
      detailItem("Giá vé", formatNumber(event.price)),
      detailItem("Vé còn lại", `${event.available_tickets}/${event.total_tickets}`),
    ]),
    actions,
  ]);
}

function renderOrganizerEvents() {
  organizerEventList.replaceChildren();
  organizerEventList.setAttribute("aria-busy", "false");
  if (!state.organizerEvents.length) {
    organizerEventList.append(
      emptyState(
        state.organizerStatus ? "Không có sự kiện ở trạng thái này" : "Bạn chưa có sự kiện",
        state.organizerStatus
          ? "Chọn trạng thái khác để xem toàn bộ sự kiện của bạn."
          : "Tạo bản nháp đầu tiên bằng biểu mẫu bên cạnh.",
      ),
    );
  } else {
    organizerEventList.append(...state.organizerEvents.map(organizerEventCard));
  }
  select("#organizer-page-label").textContent =
    `Trang ${state.organizerPage} / ${state.organizerTotalPages}`;
  select("#organizer-previous").disabled = state.organizerPage <= 1;
  select("#organizer-next").disabled = state.organizerPage >= state.organizerTotalPages;
}

async function loadOrganizerEvents() {
  if (session.user?.role !== "ORGANIZER") return;
  select("#organizer-summary").textContent = "";
  organizerEventList.setAttribute("aria-busy", "true");
  organizerEventList.replaceChildren(loadingState("Đang tải sự kiện của bạn…"));
  try {
    const result = await api.get("/api/events/mine", {
      auth: true,
      query: {
        page: state.organizerPage,
        size: 8,
        status: state.organizerStatus,
      },
    });
    state.organizerEvents = result.items;
    state.organizerPage = result.page;
    state.organizerTotalPages = Math.max(1, result.total_pages);
    select("#organizer-summary").textContent = `${result.total} sự kiện thuộc tài khoản của bạn.`;
    renderOrganizerEvents();
  } catch (error) {
    organizerEventList.setAttribute("aria-busy", "false");
    organizerEventList.replaceChildren(
      emptyState("Không thể tải bảng điều khiển", error.message || "Vui lòng thử lại sau."),
    );
    notify(error.message, "error");
  }
}

async function createEvent(submitEvent) {
  submitEvent.preventDefault();
  const form = submitEvent.currentTarget;
  await withPending(form, async () => {
    setFormMessage(form);
    const values = new FormData(form);
    try {
      const payload = {
        title: values.get("title").trim(),
        description: values.get("description").trim(),
        category: values.get("category").trim(),
        city: values.get("city").trim(),
        location: values.get("location").trim(),
        start_time: new Date(values.get("start_time")).toISOString(),
        end_time: new Date(values.get("end_time")).toISOString(),
        total_tickets: Number(values.get("total_tickets")),
        price: values.get("price"),
      };
      const event = await api.post("/api/events", payload, { auth: true });
      form.reset();
      setDefaultEventDates();
      state.organizerPage = 1;
      state.organizerStatus = "";
      select("#organizer-status-filter").value = "";
      await loadOrganizerEvents();
      setFormMessage(form, `Đã tạo bản nháp #${event.id}.`, "success");
      notify("Bản nháp đã được tạo. Kiểm tra trước khi phát hành.", "success");
    } catch (error) {
      setFormMessage(form, error.message);
    }
  });
}

function fillEventEditForm(event) {
  const values = {
    title: event.title,
    description: event.description,
    category: event.category,
    city: event.city,
    location: event.location,
    start_time: localDateTimeValue(new Date(event.start_time)),
    end_time: localDateTimeValue(new Date(event.end_time)),
    total_tickets: event.total_tickets,
    price: event.price,
  };
  Object.entries(values).forEach(([name, value]) => {
    eventEditForm.elements.namedItem(name).value = value;
  });
}

async function openEventEditor(eventId) {
  state.editingEvent = null;
  eventEditForm.hidden = true;
  eventEditForm.reset();
  setFormMessage(eventEditForm);
  const loading = select("#event-edit-loading");
  loading.hidden = false;
  loading.textContent = "Đang tải thông tin sự kiện…";
  if (!eventEditDialog.open) eventEditDialog.showModal();
  try {
    const event = await api.get(`/api/events/${eventId}`, { auth: true });
    if (!eventEditDialog.open) return;
    if (event.status !== "DRAFT") {
      throw new Error("Chỉ bản nháp mới có thể chỉnh sửa.");
    }
    state.editingEvent = event;
    fillEventEditForm(event);
    loading.hidden = true;
    eventEditForm.hidden = false;
    select("#edit-event-title").focus();
  } catch (error) {
    loading.textContent = error.message || "Không thể tải bản nháp để chỉnh sửa.";
    await loadOrganizerEvents();
  }
}

function eventEditPayload(form, original) {
  const values = new FormData(form);
  const payload = {};
  ["title", "description", "category", "city", "location"].forEach((name) => {
    const value = values.get(name).trim();
    if (value !== original[name]) payload[name] = value;
  });

  ["start_time", "end_time"].forEach((name) => {
    const formValue = values.get(name);
    const originalValue = localDateTimeValue(new Date(original[name]));
    if (formValue !== originalValue) payload[name] = new Date(formValue).toISOString();
  });

  const totalTickets = Number(values.get("total_tickets"));
  if (totalTickets !== original.total_tickets) payload.total_tickets = totalTickets;
  const price = values.get("price");
  if (Number(price) !== Number(original.price)) payload.price = price;
  return payload;
}

async function updateEvent(submitEvent) {
  submitEvent.preventDefault();
  const form = submitEvent.currentTarget;
  if (!state.editingEvent) return;
  await withPending(form, async () => {
    setFormMessage(form);
    try {
      const eventId = state.editingEvent.id;
      const payload = eventEditPayload(form, state.editingEvent);
      if (!Object.keys(payload).length) {
        setFormMessage(form, "Hãy thay đổi ít nhất một trường trước khi lưu.");
        return;
      }
      const updated = await api.patch(`/api/events/${eventId}`, payload, { auth: true });
      eventEditDialog.close();
      state.editingEvent = null;
      notify(`Đã cập nhật bản nháp #${updated.id}.`, "success");
      await Promise.all([loadOrganizerEvents(), loadEvents()]);
    } catch (error) {
      setFormMessage(form, error.message);
    }
  });
}

async function organizerAction(action, eventId, button) {
  if (action === "view") {
    await openEvent(eventId);
    return;
  }
  if (action === "edit") {
    await openEventEditor(eventId);
    return;
  }
  if (action === "delete" && !window.confirm("Xóa vĩnh viễn bản nháp này?")) return;
  if (action === "cancel" && !window.confirm("Hủy sự kiện này? Trạng thái này không thể hoàn tác.")) return;

  const actionButtons = selectAll("button", button.closest(".organizer-event-card"));
  actionButtons.forEach((actionButton) => {
    actionButton.disabled = true;
  });
  try {
    if (action === "delete") {
      await api.delete(`/api/events/${eventId}`, { auth: true });
      if (state.organizerEvents.length === 1 && state.organizerPage > 1) {
        state.organizerPage -= 1;
      }
      notify("Đã xóa bản nháp.", "success");
    } else {
      await api.patch(`/api/events/${eventId}/${action}`, undefined, { auth: true });
      notify(action === "publish" ? "Sự kiện đã được phát hành." : "Sự kiện đã được hủy.", "success");
    }
    await Promise.all([loadOrganizerEvents(), loadEvents()]);
  } catch (error) {
    notify(error.message, "error");
    actionButtons.forEach((actionButton) => {
      actionButton.disabled = false;
    });
  }
}

function localDateTimeValue(date) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

function setDefaultEventDates() {
  const start = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
  start.setHours(19, 0, 0, 0);
  const end = new Date(start.getTime() + 3 * 60 * 60 * 1000);
  select("#event-start").value = localDateTimeValue(start);
  select("#event-end").value = localDateTimeValue(end);
}

function bindNavigation() {
  selectAll("[data-view]").forEach((button) => {
    button.addEventListener("click", () => showView(button.dataset.view));
  });
  select("#auth-open-button").addEventListener("click", () => {
    showAuthTab("login");
    showView("auth");
  });
  select("#hero-auth-button").addEventListener("click", () => {
    if (session.user) {
      showView(session.user.role === "ORGANIZER" ? "organizer" : "bookings");
    } else {
      showAuthTab("register");
      showView("auth");
    }
  });
  select("#logout-button").addEventListener("click", () => {
    session.clear();
    notify("Bạn đã đăng xuất. Dữ liệu phiên được xóa khỏi giao diện.", "success");
    showView("events");
  });
}

function bindAuthentication() {
  select("#login-tab").addEventListener("click", () => showAuthTab("login"));
  select("#register-tab").addEventListener("click", () => showAuthTab("register"));

  select("#login-form").addEventListener("submit", async (submitEvent) => {
    submitEvent.preventDefault();
    const form = submitEvent.currentTarget;
    await withPending(form, async () => {
      setFormMessage(form);
      const values = new FormData(form);
      try {
        const user = await session.login(values.get("email"), values.get("password"));
        form.reset();
        notify(`Chào mừng ${user.full_name} quay lại.`, "success");
        showView(user.role === "ORGANIZER" ? "organizer" : "events");
      } catch (error) {
        setFormMessage(form, error.message);
      }
    });
  });

  select("#register-form").addEventListener("submit", async (submitEvent) => {
    submitEvent.preventDefault();
    const form = submitEvent.currentTarget;
    await withPending(form, async () => {
      setFormMessage(form);
      const values = new FormData(form);
      try {
        const user = await session.register({
          full_name: values.get("full_name").trim(),
          email: values.get("email").trim(),
          password: values.get("password"),
          role: values.get("role"),
        });
        form.reset();
        notify("Tạo tài khoản và đăng nhập thành công.", "success");
        showView(user.role === "ORGANIZER" ? "organizer" : "events");
      } catch (error) {
        setFormMessage(form, error.message);
      }
    });
  });
}

function bindEventDiscovery() {
  const filters = select("#event-filters");
  const query = select("#filter-query");
  const heroQuery = select("#hero-query");

  select("#hero-search").addEventListener("submit", (submitEvent) => {
    submitEvent.preventDefault();
    query.value = heroQuery.value;
    filters.requestSubmit();
    select("#catalogue-heading").focus({ preventScroll: true });
    select("#event-catalogue").scrollIntoView();
  });
  filters.addEventListener("submit", (submitEvent) => {
    submitEvent.preventDefault();
    const values = new FormData(submitEvent.currentTarget);
    const [sortBy, sortDir] = values.get("sort").split(":");
    state.eventQuery = {
      q: values.get("q").trim(),
      city: values.get("city").trim(),
      category: values.get("category").trim(),
      sort_by: sortBy,
      sort_dir: sortDir,
    };
    heroQuery.value = state.eventQuery.q;
    state.eventPage = 1;
    loadEvents();
  });
  filters.addEventListener("reset", () => {
    window.setTimeout(() => {
      heroQuery.value = "";
      state.eventQuery = {};
      state.eventPage = 1;
      loadEvents();
    }, 0);
  });
  select("#refresh-events").addEventListener("click", loadEvents);
  select("#events-previous").addEventListener("click", () => {
    state.eventPage = Math.max(1, state.eventPage - 1);
    loadEvents();
  });
  select("#events-next").addEventListener("click", () => {
    state.eventPage += 1;
    loadEvents();
  });
  eventGrid.addEventListener("click", (clickEvent) => {
    const button = clickEvent.target.closest("[data-event-id]");
    if (button) openEvent(Number(button.dataset.eventId));
  });
}

function bindBookings() {
  select("#refresh-bookings").addEventListener("click", loadBookings);
  select("#refresh-reservations").addEventListener("click", loadReservations);
  select("#bookings-previous").addEventListener("click", () => {
    state.bookingPage = Math.max(1, state.bookingPage - 1);
    loadBookings();
  });
  select("#bookings-next").addEventListener("click", () => {
    state.bookingPage += 1;
    loadBookings();
  });
  bookingList.addEventListener("click", (clickEvent) => {
    const detail = clickEvent.target.closest("[data-booking-detail]");
    if (detail) openBooking(Number(detail.dataset.bookingDetail));
    const cancel = clickEvent.target.closest("[data-booking-cancel]");
    if (cancel) {
      cancelBooking(
        Number(cancel.dataset.bookingCancel),
        Number(cancel.dataset.eventId),
        cancel,
      );
    }
  });
  reservationList.addEventListener("click", (clickEvent) => {
    const bookingDetail = clickEvent.target.closest("[data-booking-detail]");
    if (bookingDetail) {
      openBooking(Number(bookingDetail.dataset.bookingDetail));
      return;
    }
    const button = clickEvent.target.closest("[data-reservation-action]");
    if (!button) return;
    const action = button.dataset.reservationAction;
    const reservationId = Number(button.dataset.reservationId);
    if (action === "refresh") loadReservations();
    else mutateReservation(action, reservationId, button);
  });
}

function bindOrganizer() {
  select("#event-create-form").addEventListener("submit", createEvent);
  eventEditForm.addEventListener("submit", updateEvent);
  select("#organizer-filter-form").addEventListener("submit", (submitEvent) => {
    submitEvent.preventDefault();
    state.organizerStatus = new FormData(submitEvent.currentTarget).get("status");
    state.organizerPage = 1;
    loadOrganizerEvents();
  });
  select("#refresh-organizer-events").addEventListener("click", loadOrganizerEvents);
  select("#organizer-previous").addEventListener("click", () => {
    state.organizerPage = Math.max(1, state.organizerPage - 1);
    loadOrganizerEvents();
  });
  select("#organizer-next").addEventListener("click", () => {
    state.organizerPage += 1;
    loadOrganizerEvents();
  });
  organizerEventList.addEventListener("click", (clickEvent) => {
    const button = clickEvent.target.closest("[data-organizer-action]");
    if (button) {
      organizerAction(button.dataset.organizerAction, Number(button.dataset.eventId), button);
    }
  });
}

function bindDialogs() {
  selectAll("[data-close-dialog]").forEach((button) => {
    button.addEventListener("click", () => select(`#${button.dataset.closeDialog}`).close());
  });
  [eventDialog, eventEditDialog, bookingDialog].forEach((dialog) => {
    dialog.addEventListener("click", (clickEvent) => {
      if (clickEvent.target === dialog) dialog.close();
    });
  });
  eventEditDialog.addEventListener("close", () => {
    state.editingEvent = null;
    eventEditForm.reset();
    setFormMessage(eventEditForm);
  });
}

async function initialize() {
  bindNavigation();
  bindAuthentication();
  bindEventDiscovery();
  bindBookings();
  bindOrganizer();
  bindDialogs();
  setDefaultEventDates();
  renderBookings();
  renderReservations();
  renderOrganizerEvents();
  await session.restore();
  await loadEvents();
}

initialize();
