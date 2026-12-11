/* سامانه مدیریت تخلفات – app.js نسخه ۲.۴ (خوانا و بهبودیافته) */
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];

const state = {
  map: null,
  mapPromise: null,
  provinces: [],
  counties: [],
  users: [],
  violations: [],
  editingUser: null,
  activeView: "map",
  markers: [],
  layerDefaults: {},
};

const kindNames = { freight: "باربری", passenger: "سواری" };
const statusNames = {
  pending: "در انتظار بررسی",
  approved: "تأییدشده",
  rejected: "ردشده",
  resolved: "رسیدگی‌شده",
};

const layerDefaults = {
  "iran-border": true,
  "province-boundaries": false,
  boundaries: false,
  background: true,
  ocean: true,
  land: true,
  "water-polygons": true,
  "water-lines": true,
  "water-polygons-labels": true,
  "water-lines-labels": true,
  "dam-polygons": true,
  "street-polygons": true,
  streets: true,
  "road-motorway": true,
  "road-trunk": true,
  "road-primary": true,
  "road-secondary": true,
  "road-tertiary": true,
  "street-labels": true,
  "street-polygon-labels": true,
  "street-exit-labels": true,
  ferries: true,
  aerialways: true,
  boundaries: false,
  "boundary-labels": true,
  "place-labels": true,
  "poi-labels": true,
  buildings: true,
  bridges: true,
  "public-transport-labels": true,
  "violation-clusters": true,
  "violation-unclustered": true,
  "violation-heatmap": false,
};

/* ---------- helpers ---------- */
function esc(v) {
  return String(v ?? "—").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

function digits(v) {
  return String(v ?? "")
    .replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d))
    .replace(/[٠-٩]/g, (d) => "٠١٢٣٤٥٦٧٨٩".indexOf(d));
}

function toast(message, type = "") {
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.textContent = message;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 4300);
}

function setLoading(btn, loading, label = "در حال انجام...") {
  if (!btn) return;
  if (loading) {
    btn.dataset.prevText = btn.textContent;
    btn.disabled = true;
    btn.textContent = label;
  } else {
    btn.disabled = false;
    btn.textContent = btn.dataset.prevText || btn.textContent;
  }
}

async function api(url, options = {}) {
  const opts = { ...options };
  // اگر FormData باشد Content-Type را دستی نگذار
  if (!(opts.body instanceof FormData)) {
    opts.headers = {
      "Content-Type": "application/json",
      ...(opts.headers || {}),
    };
  }
  const res = await fetch(url, opts);
  let data = {};
  try {
    data = await res.json();
  } catch {
    /* empty */
  }
  if (!res.ok) {
    const detail =
      typeof data.detail === "string"
        ? data.detail
        : Array.isArray(data.detail)
          ? data.detail.map((d) => d.msg || d).join("؛ ")
          : data.detail?.msg || "درخواست با خطا مواجه شد.";
    throw new Error(detail);
  }
  return data;
}

/* ---------- view / menu ---------- */
function showView(view, title, eyebrow = "") {
  state.activeView = view;
  $("#mapView").hidden = view !== "map";
  $("#contentView").hidden = view === "map";
  if (view !== "map") {
    ["floatingFilterPanel", "floatingResultsPanel"].forEach((id) => {
      const el = $("#" + id);
      if (el) el.hidden = true;
    });
  }
  if (view === "map") {
    if (state.map) setTimeout(() => state.map.resize(), 100);
    return;
  }
  $("#viewTitle").textContent = title;
  $("#viewEyebrow").textContent = eyebrow;
  $$("[data-view]").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === view)
  );
}

function menuToggle(menu) {
  const group = $(`[data-menu="${menu}"]`).closest(".nav-group");
  const was = group.classList.contains("open");
  $$(".nav-group").forEach((g) => g.classList.remove("open"));
  if (!was) group.classList.add("open");
  $$(".nav-main").forEach((b) =>
    b.classList.toggle("active", b.dataset.menu === menu && !was)
  );
}

function provinceOptions(selected = "") {
  return (
    `<option value="">انتخاب استان</option>` +
    state.provinces
      .map(
        (p) =>
          `<option value="${p.id}" ${
            String(p.id) === String(selected) ? "selected" : ""
          }>${esc(p.name)}</option>`
      )
      .join("")
  );
}

function countyOptions(list, selected = "") {
  return (
    `<option value="">انتخاب شهرستان</option>` +
    list
      .map(
        (c) =>
          `<option value="${c.id}" ${
            String(c.id) === String(selected) ? "selected" : ""
          }>${esc(c.name)}</option>`
      )
      .join("")
  );
}

async function loadProvinces() {
  state.provinces = await api("/api/locations/provinces");
}

async function loadCounties(provinceId) {
  if (!provinceId) {
    state.counties = [];
    return [];
  }
  state.counties = await api(
    `/api/locations/counties?province_id=${encodeURIComponent(provinceId)}`
  );
  return state.counties;
}

/* ---------- Users ---------- */
async function renderUsers() {
  showView("users", "مدیریت کاربران", "مدیریت");
  state.users = await api("/api/users");
  state.editingUser = null;
  drawUsers();
}

function drawUsers() {
  const editing = state.editingUser || {};
  $("#viewBody").innerHTML = `
  <div class="section-heading">
    <div>
      <h3>${editing.id ? "ویرایش کاربر" : "ثبت کاربر جدید"}</h3>
      <p>اطلاعات هویتی و محل خدمت کارمند را ثبت کنید. کد ملی با الگوریتم استاندارد ایران اعتبارسنجی می‌شود.</p>
    </div>
    <span class="map-count">${state.users.length} کاربر</span>
  </div>
  <form id="userForm">
    <div class="form-grid">
      <div class="field">
        <label for="firstName">نام</label>
        <input id="firstName" name="first_name" required maxlength="80"
               value="${esc(editing.first_name || "")}" placeholder="نام کارمند">
      </div>
      <div class="field">
        <label for="lastName">نام خانوادگی</label>
        <input id="lastName" name="last_name" required maxlength="100"
               value="${esc(editing.last_name || "")}" placeholder="نام خانوادگی">
      </div>
      <div class="field">
        <label for="nationalId">کد ملی</label>
        <input id="nationalId" name="national_id" required inputmode="numeric"
               maxlength="10" minlength="10"
               value="${esc(editing.national_id || "")}" placeholder="۱۰ رقم">
      </div>
      <div class="field">
        <label for="userProvince">استان محل خدمت</label>
        <select id="userProvince" name="province_id" required>
          ${provinceOptions(editing.province_id)}
        </select>
      </div>
      <div class="field">
        <label for="userCounty">شهرستان محل خدمت</label>
        <select id="userCounty" name="county_id" required
                ${editing.province_id ? "" : "disabled"}>
          <option value="">ابتدا استان را انتخاب کنید</option>
        </select>
      </div>
    </div>
    <div class="form-actions">
      <button type="submit" class="primary-button">${
        editing.id ? "ذخیره تغییرات" : "ثبت کاربر"
      }</button>
      ${
        editing.id
          ? `<button type="button" id="cancelEdit" class="soft-button">انصراف</button>`
          : ""
      }
    </div>
  </form>
  <div class="section-heading" style="margin-top:28px">
    <div><h3>فهرست کاربران</h3></div>
  </div>
  <div class="table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th>نام</th><th>کد ملی</th><th>محل خدمت</th><th></th>
        </tr>
      </thead>
      <tbody>
        ${
          state.users.length
            ? state.users
                .map(
                  (u) => `
          <tr>
            <td>${esc(u.first_name)} ${esc(u.last_name)}</td>
            <td dir="ltr">${esc(u.national_id)}</td>
            <td>${esc(u.province_name)} / ${esc(u.county_name)}</td>
            <td class="row-actions">
              <button data-edit="${u.id}" class="soft-button">ویرایش</button>
              <button data-del="${u.id}" class="danger-button">حذف</button>
            </td>
          </tr>`
                )
                .join("")
            : `<tr><td colspan="4" class="muted">هنوز کاربری ثبت نشده است.</td></tr>`
        }
      </tbody>
    </table>
  </div>`;

  const provinceSel = $("#userProvince");
  const countySel = $("#userCounty");

  async function fillCounties(pid, selected) {
    countySel.disabled = true;
    const list = await loadCounties(pid);
    countySel.innerHTML = countyOptions(list, selected);
    countySel.disabled = !pid || !list.length;
    if (pid && !list.length)
      toast(
        "فهرست شهرستان‌ها در دسترس نیست. اسکریپت prepare_admin_data.ps1 را اجرا کنید.",
        "error"
      );
  }

  if (editing.province_id) fillCounties(editing.province_id, editing.county_id);
  provinceSel.addEventListener("change", () =>
    fillCounties(provinceSel.value, "")
  );

  $("#userForm").addEventListener("submit", saveUser);
  $("#cancelEdit")?.addEventListener("click", () => {
    state.editingUser = null;
    drawUsers();
  });

  $$("[data-edit]").forEach((b) =>
    b.addEventListener("click", () => {
      state.editingUser = state.users.find(
        (u) => String(u.id) === b.dataset.edit
      );
      drawUsers();
    })
  );
  $$("[data-del]").forEach((b) =>
    b.addEventListener("click", async () => {
      if (!confirm("آیا از حذف این کاربر مطمئن هستید؟")) return;
      try {
        await api(`/api/users/${b.dataset.del}`, { method: "DELETE" });
        toast("کاربر حذف شد.");
        renderUsers();
      } catch (e) {
        toast(e.message, "error");
      }
    })
  );
}

async function saveUser(e) {
  e.preventDefault();
  const f = new FormData(e.currentTarget);
  const body = {
    first_name: f.get("first_name"),
    last_name: f.get("last_name"),
    national_id: digits(f.get("national_id")),
    province_id: Number(f.get("province_id")),
    county_id: Number(f.get("county_id")),
  };
  if (state.editingUser?.id) body.id = state.editingUser.id;
  const btn = e.currentTarget.querySelector('button[type="submit"]');
  setLoading(btn, true, "در حال ذخیره...");
  try {
    await api("/api/users", { method: "POST", body: JSON.stringify(body) });
    toast(body.id ? "تغییرات ذخیره شد." : "کاربر ثبت شد.");
    state.editingUser = null;
    renderUsers();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    setLoading(btn, false);
  }
}

/* ---------- Import (file upload) ---------- */
function renderImport() {
  showView("import", "خواندن فایل تخلفات", "دریافت اطلاعات");
  $("#viewBody").innerHTML = `
  <div class="section-heading">
    <div>
      <h3>ورود فایل JSON</h3>
      <p>گزارش‌ها با استفاده از کد ملی بازرس به کاربر و محل خدمت او متصل می‌شوند.</p>
    </div>
  </div>
  <div class="notice">
    فایل اصلی فقط خوانده می‌شود و هیچ تغییری در آن ایجاد نخواهد شد.
    رکوردهایی که برای کد ملی بازرس آن‌ها کاربری پیدا نشود، وارد جدول تخلفات نمی‌شوند.
  </div>
  <div class="file-drop">
    <strong>انتخاب فایل گزارش‌های تخلف</strong>
    <p>فایل JSON خروجی سامانه را انتخاب کنید (حداکثر ۵۰ مگابایت).</p>
    <input id="importFile" type="file" accept=".json,application/json">
  </div>
  <div id="selectedFile" class="muted" style="margin-top:10px">هنوز فایلی انتخاب نشده است.</div>
  <div class="form-actions">
    <button id="startImport" class="primary-button" disabled>
      شروع دریافت و ذخیره در بانک اطلاعاتی
    </button>
  </div>
  <div id="importProgress" class="import-progress" hidden>
    <div class="progress-bar"><div class="progress-fill"></div></div>
    <span class="progress-text">در حال ارسال و پردازش فایل...</span>
  </div>
  <div id="importResult"></div>`;

  const input = $("#importFile");
  input.addEventListener("change", () => {
    const f = input.files[0];
    $("#selectedFile").textContent = f
      ? `${f.name} (${(f.size / 1024).toFixed(1)} کیلوبایت)`
      : "هنوز فایلی انتخاب نشده است.";
    $("#startImport").disabled = !f;
  });

  $("#startImport").addEventListener("click", async () => {
    const file = input.files[0];
    if (!file) return;
    const btn = $("#startImport");
    const progress = $("#importProgress");
    setLoading(btn, true, "در حال پردازش...");
    progress.hidden = false;
    try {
      const form = new FormData();
      form.append("file", file);
      const result = await api("/api/import", { method: "POST", body: form });
      $("#importResult").innerHTML = `
        <div class="notice success" style="margin-top:18px">
          <strong>پردازش فایل به پایان رسید.</strong>
          <div class="stats-row" style="margin:12px 0 0">
            <div class="stat-card"><small>کل رکوردها</small><strong>${result.total}</strong></div>
            <div class="stat-card"><small>ذخیره‌شده</small><strong>${result.imported}</strong></div>
            <div class="stat-card"><small>تکراری</small><strong>${result.duplicates}</strong></div>
            <div class="stat-card"><small>بدون کاربر</small><strong>${result.unmatched}</strong></div>
            <div class="stat-card"><small>خطا</small><strong>${result.errors}</strong></div>
          </div>
        </div>`;
      toast("فرایند دریافت اطلاعات انجام شد.");
      updateHealth();
    } catch (err) {
      $("#importResult").innerHTML = `<div class="notice error" style="margin-top:15px">${esc(
        err.message
      )}</div>`;
      toast(err.message, "error");
    } finally {
      setLoading(btn, false);
      progress.hidden = true;
    }
  });
}

/* ---------- Import history ---------- */
async function renderHistory() {
  showView("import-history", "سوابق دریافت اطلاعات", "دریافت اطلاعات");
  const logs = await api("/api/import-logs");
  $("#viewBody").innerHTML = `
  <div class="section-heading">
    <div><h3>سوابق ورود فایل‌ها</h3>
    <p>نتیجه پردازش فایل‌های JSON در این بخش ثبت می‌شود.</p></div>
  </div>
  <div class="table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th>نام فایل</th><th>کل</th><th>واردشده</th>
          <th>تکراری</th><th>بدون کاربر</th><th>خطا</th><th>زمان</th>
        </tr>
      </thead>
      <tbody>
        ${
          logs.length
            ? logs
                .map(
                  (l) => `
          <tr>
            <td>${esc(l.file_name)}</td>
            <td>${l.total_count}</td>
            <td>${l.imported_count}</td>
            <td>${l.duplicate_count}</td>
            <td>${l.unmatched_count}</td>
            <td>${l.error_count}</td>
            <td dir="ltr" style="font-size:11px">${esc(
              (l.created_at || "").slice(0, 19)
            )}</td>
          </tr>`
                )
                .join("")
            : `<tr><td colspan="7" class="muted">سابقه‌ای ثبت نشده است.</td></tr>`
        }
      </tbody>
    </table>
  </div>`;
}

/* ---------- Settings ---------- */
async function renderSettings() {
  showView("settings", "تنظیمات سامانه", "مدیریت");
  const settings = await api("/api/settings");
  const health = await api("/api/health");
  $("#viewBody").innerHTML = `
  <div class="section-heading">
    <div><h3>تنظیمات و وضعیت</h3>
    <p>نسخه schema و تنظیمات نقشه.</p></div>
  </div>
  <div class="stats-row">
    <div class="stat-card"><small>نسخه برنامه</small><strong>${esc(
      health.app_version || "—"
    )}</strong></div>
    <div class="stat-card"><small>نسخه schema</small><strong>${esc(
      health.schema_version || "—"
    )}</strong></div>
    <div class="stat-card"><small>کاربران</small><strong>${
      health.users
    }</strong></div>
    <div class="stat-card"><small>تخلفات</small><strong>${
      health.violations
    }</strong></div>
  </div>
  <form id="settingsForm" style="margin-top:22px">
    <div class="form-grid">
      <div class="field">
        <label for="mapZoom">زوم اولیه نقشه (۴ تا ۱۴)</label>
        <input id="mapZoom" name="map_zoom" type="number" min="4" max="14"
               value="${esc(settings.map_zoom || "5")}">
      </div>
    </div>
    <div class="form-actions">
      <button type="submit" class="primary-button">ذخیره تنظیمات</button>
      <a class="soft-button" href="/api/export/violations.csv" download>
        خروجی CSV همه تخلفات
      </a>
    </div>
  </form>`;

  $("#settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const zoom = Number($("#mapZoom").value);
    try {
      await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ map_zoom: String(zoom) }),
      });
      toast("تنظیمات ذخیره شد.");
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

/* ---------- Filters view ---------- */
async function renderFilters() {
  showView("filters", "فیلتر و نمایش روی نقشه", "نمایش اطلاعات");
  $("#viewBody").innerHTML = `
  <div class="section-heading">
    <div><h3>فیلتر گزارش‌ها</h3>
    <p>با انتخاب فیلتر، گزارش‌های دارای مختصات روی نقشه نمایش داده می‌شوند.</p></div>
  </div>
  <div class="form-grid">
    <div class="field">
      <label for="filterProvince">استان</label>
      <select id="filterProvince">${provinceOptions()}</select>
    </div>
    <div class="field">
      <label for="filterCounty">شهرستان</label>
      <select id="filterCounty" disabled>
        <option value="">ابتدا استان را انتخاب کنید</option>
      </select>
    </div>
    <div class="field">
      <label for="filterKind">نوع ناوگان</label>
      <select id="filterKind">
        <option value="">همه ناوگان‌ها</option>
        <option value="freight">باربری</option>
        <option value="passenger">سواری</option>
      </select>
    </div>
    <div class="field">
      <label for="filterDateFrom">از تاریخ</label>
      <input type="date" id="filterDateFrom" dir="ltr">
    </div>
    <div class="field">
      <label for="filterDateTo">تا تاریخ</label>
      <input type="date" id="filterDateTo" dir="ltr">
    </div>
  </div>
  <div class="notice">
    با انتخاب استان، فهرست شهرستان‌های همان استان فعال می‌شود.
    انتخاب شهرستان، نوع ناوگان و بازه تاریخ اختیاری است.
  </div>
  <div class="form-actions">
    <button id="applyFilters" class="primary-button">نمایش گزارش‌ها روی نقشه</button>
    <button id="clearFilters" class="soft-button">حذف فیلترها</button>
    <a id="exportCsvLink" class="soft-button" href="/api/export/violations.csv" download>
      خروجی CSV
    </a>
    <a id="exportXlsxLink" class="soft-button" href="/api/export/violations.xlsx" download>
      خروجی Excel
    </a>
  </div>`;

  const p = $("#filterProvince");
  const c = $("#filterCounty");
  p.addEventListener("change", async () => {
    c.disabled = true;
    const list = await loadCounties(p.value);
    c.innerHTML = countyOptions(list);
    c.disabled = !p.value || !list.length;
    if (p.value && !list.length)
      toast(
        "فهرست شهرستان‌ها در دسترس نیست. اسکریپت prepare_admin_data.ps1 را اجرا کنید.",
        "error"
      );
  });

  function buildFilterQs() {
    const qs = new URLSearchParams();
    if (p.value) qs.set("province_id", p.value);
    if (c.value) qs.set("county_id", c.value);
    if ($("#filterKind").value) qs.set("kind", $("#filterKind").value);
    const df = $("#filterDateFrom")?.value;
    const dt = $("#filterDateTo")?.value;
    if (df) qs.set("date_from", df);
    if (dt) qs.set("date_to", dt);
    return qs;
  }

  function updateExportLink() {
    const qs = buildFilterQs();
    const q = qs.toString() ? "?" + qs : "";
    $("#exportCsvLink").href = "/api/export/violations.csv" + q;
    $("#exportXlsxLink").href = "/api/export/violations.xlsx" + q;
  }
  p.addEventListener("change", updateExportLink);
  c.addEventListener("change", updateExportLink);
  $("#filterKind").addEventListener("change", updateExportLink);
  $("#filterDateFrom")?.addEventListener("change", updateExportLink);
  $("#filterDateTo")?.addEventListener("change", updateExportLink);

  $("#applyFilters").addEventListener("click", async () => {
    const btn = $("#applyFilters");
    setLoading(btn, true, "در حال بارگذاری...");
    const qs = buildFilterQs();
    qs.set("page_size", "2000");
    qs.set("with_coords_only", "true");
    try {
      const result = await api("/api/violations?" + qs.toString());
      state.violations = result.violations;
      await showMapWithViolations(
        result.violations,
        `نتیجه فیلتر: ${result.count.toLocaleString("fa-IR")} گزارش`
      );
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setLoading(btn, false);
    }
  });

  $("#clearFilters").addEventListener("click", () => {
    p.value = "";
    c.innerHTML = '<option value="">ابتدا استان را انتخاب کنید</option>';
    c.disabled = true;
    $("#filterKind").value = "";
    if ($("#filterDateFrom")) $("#filterDateFrom").value = "";
    if ($("#filterDateTo")) $("#filterDateTo").value = "";
    updateExportLink();
  });
}

/* ---------- Floating map tools ---------- */
function closeFloatingPanels() {
  ["floatingFilterPanel", "floatingResultsPanel"].forEach((id) => {
    const el = $("#" + id);
    if (el) el.hidden = true;
  });
}

function initializeFloatingMapTools() {
  const filter = $("#floatingFilterPanel");
  const results = $("#floatingResultsPanel");
  const layers = $("#mapLayers");

  $("#floatingProvince").innerHTML = provinceOptions();

  $("#floatingFilterToggle").addEventListener("click", () => {
    const open = filter.hidden;
    closeFloatingPanels();
    filter.hidden = !open;
  });
  $("#floatingLayersToggle").addEventListener("click", () => {
    closeFloatingPanels();
    layers.open = !layers.open;
  });
  $("#floatingResultsToggle").addEventListener("click", () => {
    const open = results.hidden;
    closeFloatingPanels();
    results.hidden = !open;
  });

  $$("[data-close-panel]").forEach((b) =>
    b.addEventListener("click", () => {
      const panel =
        b.dataset.closePanel === "filter" ? filter : results;
      if (panel) panel.hidden = true;
    })
  );

  const fp = $("#floatingProvince");
  const fc = $("#floatingCounty");
  fp.addEventListener("change", async () => {
    fc.disabled = true;
    const list = await loadCounties(fp.value);
    fc.innerHTML = countyOptions(list);
    fc.disabled = !fp.value || !list.length;
  });

  $("#floatingApplyFilters").addEventListener("click", async () => {
    const qs = new URLSearchParams();
    if (fp.value) qs.set("province_id", fp.value);
    if (fc.value) qs.set("county_id", fc.value);
    if ($("#floatingKind").value) qs.set("kind", $("#floatingKind").value);
    const df = $("#floatingDateFrom")?.value;
    const dt = $("#floatingDateTo")?.value;
    if (df) qs.set("date_from", df);
    if (dt) qs.set("date_to", dt);
    qs.set("page_size", "2000");
    qs.set("with_coords_only", "true");
    try {
      const result = await api("/api/violations?" + qs.toString());
      state.violations = result.violations;
      await showMapWithViolations(
        result.violations,
        `نتیجه فیلتر: ${result.count.toLocaleString("fa-IR")} گزارش`
      );
      filter.hidden = true;
    } catch (e) {
      toast(e.message, "error");
    }
  });

  $("#floatingClearFilters").addEventListener("click", () => {
    fp.value = "";
    fc.innerHTML = '<option value="">ابتدا استان را انتخاب کنید</option>';
    fc.disabled = true;
    $("#floatingKind").value = "";
    if ($("#floatingDateFrom")) $("#floatingDateFrom").value = "";
    if ($("#floatingDateTo")) $("#floatingDateTo").value = "";
  });
}

/* ---------- Map layers ---------- */
function initializeLayerControls() {
  const controls = $$("input[data-map-layer]");
  controls.forEach((input) => {
    const id = input.dataset.mapLayer;
    const def = layerDefaults[id] !== undefined ? layerDefaults[id] : true;
    input.checked = def;
    applyLayer(id, input.checked);
    input.addEventListener("change", () => applyLayer(id, input.checked));
  });
  $("#showAllLayers")?.addEventListener("click", () => setLayers(true));
  $("#hideAllLayers")?.addEventListener("click", () => setLayers(false));
  $("#resetLayers")?.addEventListener("click", () => {
    controls.forEach((input) => {
      const id = input.dataset.mapLayer;
      input.checked =
        layerDefaults[id] !== undefined ? layerDefaults[id] : true;
      applyLayer(id, input.checked);
    });
  });
}

function applyLayer(id, visible) {
  if (!state.map || !state.map.isStyleLoaded()) return;
  const vis = visible ? "visible" : "none";
  // alias mapping for UI checkboxes that control multiple layers
  const mapIds =
    id === "violation-unclustered"
      ? ["violation-point"]
      : id === "violation-clusters"
        ? ["violation-clusters", "violation-cluster-count"]
        : [id];
  mapIds.forEach((lid) => {
    if (state.map.getLayer(lid)) {
      state.map.setLayoutProperty(lid, "visibility", vis);
    }
  });
}

function setLayers(visible) {
  $$("input[data-map-layer]").forEach((b) => {
    b.checked = visible;
    applyLayer(b.dataset.mapLayer, visible);
  });
}

/* ---------- Map init & violations ---------- */
async function initializeMap() {
  if (state.mapPromise) return state.mapPromise;
  state.mapPromise = (async () => {
    try {
      const status = await api("/api/map-status");
      if (!status.ready) {
        $("#map").innerHTML =
          '<div class="map-placeholder">بسته نقشه آفلاین نصب نشده است.<br>برای نصب، اسکریپت prepare_offline_map.ps1 را اجرا کنید.</div>';
        return null;
      }
      if (typeof maplibregl === "undefined")
        throw new Error("کتابخانه نقشه در دسترس نیست.");

      if (maplibregl.setRTLTextPlugin) {
        await maplibregl.setRTLTextPlugin(
          window.location.origin + "/static/mapbox-gl-rtl-text.js",
          false
        );
      }

      const response = await fetch("/static/map-style.json");
      const style = await response.json();
      for (const src of Object.values(style.sources || {})) {
        if (Array.isArray(src.tiles)) {
          src.tiles = src.tiles.map((u) =>
            u.startsWith("/") ? window.location.origin + u : u
          );
        }
      }
      if (style.glyphs?.startsWith("/"))
        style.glyphs = window.location.origin + style.glyphs;

      const mapSettings = await api("/api/settings");
      const initialZoom = Math.max(
        4,
        Math.min(14, Number(mapSettings.map_zoom || 5))
      );

      state.map = new maplibregl.Map({
        container: "map",
        style,
        center: [53, 32],
        zoom: initialZoom,
        minZoom: 4,
        maxZoom: 14,
        attributionControl: true,
      });
      state.map.addControl(new maplibregl.NavigationControl(), "top-left");

      await new Promise((resolve, reject) => {
        state.map.once("load", resolve);
        state.map.once("error", (e) => {
          if (!state.map.loaded())
            reject(e.error || new Error("خطای بارگذاری نقشه"));
        });
      });

      // Iran border GeoJSON
      try {
        const iranBoundaryResponse = await fetch(
          "/static/boundaries/iran-border.geojson"
        );
        if (iranBoundaryResponse.ok) {
          const iranBoundaryData = await iranBoundaryResponse.json();
          if (!state.map.getSource("iran-border-source")) {
            state.map.addSource("iran-border-source", {
              type: "geojson",
              data: iranBoundaryData,
            });
          }
          if (!state.map.getLayer("iran-border")) {
            state.map.addLayer(
              {
                id: "iran-border",
                type: "line",
                source: "iran-border-source",
                paint: {
                  "line-color": "#174f91",
                  "line-width": [
                    "interpolate",
                    ["linear"],
                    ["zoom"],
                    4,
                    1.5,
                    7,
                    2.0,
                    10,
                    2.8,
                    14,
                    3.8,
                  ],
                  "line-opacity": 1,
                },
              },
              "boundary-labels"
            );
          }
        }
      } catch (e) {
        console.warn("Iran boundary load failed", e);
      }

      // Province boundaries from vector tiles
      if (!state.map.getLayer("province-boundaries")) {
        try {
          state.map.addLayer(
            {
              id: "province-boundaries",
              type: "line",
              source: "iran",
              "source-layer": "boundaries",
              minzoom: 7,
              filter: ["==", ["get", "admin_level"], 4],
              paint: {
                "line-color": "#111111",
                "line-width": [
                  "interpolate",
                  ["linear"],
                  ["zoom"],
                  7,
                  0.75,
                  8,
                  1.0,
                  10,
                  1.35,
                  12,
                  1.7,
                  14,
                  2.0,
                ],
                "line-opacity": 1.0,
              },
            },
            "boundary-labels"
          );
        } catch (e) {
          console.warn("province-boundaries layer skipped", e);
        }
      }

      // Violation points with clustering
      state.map.addSource("violation-points", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
        cluster: true,
        clusterRadius: 48,
        clusterMaxZoom: 12,
      });
      state.map.addLayer({
        id: "violation-clusters",
        type: "circle",
        source: "violation-points",
        filter: ["has", "point_count"],
        paint: {
          "circle-color": "#2563eb",
          "circle-radius": [
            "step",
            ["get", "point_count"],
            17,
            10,
            21,
            50,
            26,
          ],
          "circle-stroke-width": 3,
          "circle-stroke-color": "#ffffff",
        },
      });
      state.map.addLayer({
        id: "violation-cluster-count",
        type: "symbol",
        source: "violation-points",
        filter: ["has", "point_count"],
        layout: {
          "text-field": ["get", "point_count_abbreviated"],
          "text-font": ["Noto Sans Regular"],
          "text-size": 11,
        },
        paint: { "text-color": "#ffffff" },
      });
      state.map.addLayer({
        id: "violation-point",
        type: "circle",
        source: "violation-points",
        filter: ["!", ["has", "point_count"]],
        paint: {
          "circle-radius": 7,
          "circle-color": "#e34b4b",
          "circle-stroke-width": 2,
          "circle-stroke-color": "#fff",
        },
      });

      // Heatmap layer (off by default)
      state.map.addLayer({
        id: "violation-heatmap",
        type: "heatmap",
        source: "violation-points",
        maxzoom: 15,
        layout: { visibility: "none" },
        paint: {
          "heatmap-weight": 1,
          "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 12, 2],
          "heatmap-color": [
            "interpolate",
            ["linear"],
            ["heatmap-density"],
            0, "rgba(33,102,172,0)",
            0.2, "rgb(103,169,207)",
            0.4, "rgb(209,229,240)",
            0.6, "rgb(253,219,199)",
            0.8, "rgb(239,138,98)",
            1, "rgb(178,24,43)",
          ],
          "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 4, 12, 12, 28],
          "heatmap-opacity": 0.85,
        },
      });

      state.map.on("click", "violation-clusters", (e) => {
        const f = state.map.queryRenderedFeatures(e.point, {
          layers: ["violation-clusters"],
        })[0];
        const id = f.properties.cluster_id;
        state.map
          .getSource("violation-points")
          .getClusterExpansionZoom(id, (err, zoom) => {
            if (!err)
              state.map.easeTo({
                center: f.geometry.coordinates,
                zoom,
              });
          });
      });

      state.map.on("click", "violation-point", (e) => {
        const f = e.features[0];
        const p = f.properties;
        new maplibregl.Popup({ offset: 12 })
          .setLngLat(f.geometry.coordinates)
          .setHTML(
            `<strong>${esc(p.plate || "گزارش تخلف")}</strong>
             <small>${esc(p.violation_type)} · ${esc(p.kind_label)}</small>
             <small>${esc(p.datetime)}</small>
             <small>${esc(p.province)} / ${esc(p.county)}</small>`
          )
          .addTo(state.map);
      });

      ["violation-clusters", "violation-point"].forEach((layer) => {
        state.map.on(
          "mouseenter",
          layer,
          () => (state.map.getCanvas().style.cursor = "pointer")
        );
        state.map.on(
          "mouseleave",
          layer,
          () => (state.map.getCanvas().style.cursor = "")
        );
      });

      initializeLayerControls();
      return state.map;
    } catch (err) {
      console.error(err);
      $("#map").innerHTML = `<div class="map-placeholder">خطا در بارگذاری نقشه:<br>${esc(
        err.message
      )}</div>`;
      return null;
    }
  })();
  return state.mapPromise;
}

function featureCollection(items) {
  return {
    type: "FeatureCollection",
    features: items
      .filter(
        (v) =>
          v.latitude != null &&
          v.longitude != null &&
          !Number.isNaN(+v.latitude) &&
          !Number.isNaN(+v.longitude)
      )
      .map((v) => ({
        type: "Feature",
        geometry: {
          type: "Point",
          coordinates: [+v.longitude, +v.latitude],
        },
        properties: {
          id: v.id,
          plate: v.plate_text || v.plate || "",
          violation_type: v.violation_type || "",
          kind_label: kindNames[v.kind] || v.kind || "",
          datetime: v.jalali_datetime || v.created_at || "",
          province: v.province_name || "",
          county: v.county_name || "",
          status: statusNames[v.status] || v.status || "",
        },
      })),
  };
}

async function showMapWithViolations(items, summary = "") {
  showView("map");
  const map = await initializeMap();
  if (!map) return;
  setTimeout(() => map.resize(), 100);
  const fc = featureCollection(items);
  map.getSource("violation-points")?.setData(fc);
  if ($("#floatingResultsCount"))
    $("#floatingResultsCount").textContent =
      fc.features.length.toLocaleString("fa-IR");
  if ($("#floatingResultsText"))
    $("#floatingResultsText").textContent =
      summary || "گزارش‌های دارای مختصات جغرافیایی روی نقشه";
  if (fc.features.length === 1) {
    map.flyTo({ center: fc.features[0].geometry.coordinates, zoom: 12 });
  } else if (fc.features.length > 1) {
    const bounds = new maplibregl.LngLatBounds();
    fc.features.forEach((f) => bounds.extend(f.geometry.coordinates));
    map.fitBounds(bounds, { padding: 55, maxZoom: 11, duration: 700 });
  }
}

/* ---------- Health & boot ---------- */
async function updateHealth() {
  try {
    const h = await api("/api/health");
    $("#dbStatus").textContent = `SQLite آماده · ${h.users} کاربر · ${h.violations} تخلف · v${h.app_version || ""}`;
    if (!h.county_data_ready)
      toast(
        "برای فعال‌شدن فهرست شهرستان‌ها، یک‌بار prepare_admin_data.ps1 را اجرا کنید.",
        "error"
      );
  } catch {
    $("#dbStatus").textContent = "اتصال به پایگاه داده برقرار نیست";
  }
}

async function init() {
  try {
    await loadProvinces();
    initializeFloatingMapTools();
    await updateHealth();
    await initializeMap();

    $$("[data-menu]").forEach((b) =>
      b.addEventListener("click", () => menuToggle(b.dataset.menu))
    );
    $$("[data-view]").forEach((b) =>
      b.addEventListener("click", () => {
        const view = b.dataset.view;
        if (view === "users") renderUsers();
        else if (view === "import") renderImport();
        else if (view === "import-history") renderHistory();
        else if (view === "settings") renderSettings();
        else if (view === "filters") renderFilters();
        // collapse sidebar groups after selection on narrow screens
        if (window.innerWidth < 900) {
          $$(".nav-group").forEach((g) => g.classList.remove("open"));
        }
      })
    );

    $("#homeMap")?.addEventListener("click", () => showView("map"));
    $("#backToMap")?.addEventListener("click", () => showView("map"));

    const toggle = $("#toggleSidebar");
    const sidebar = $("#controlSidebar");
    toggle?.addEventListener("click", () => {
      const collapsed = sidebar.classList.toggle("collapsed");
      toggle.setAttribute("aria-expanded", String(!collapsed));
      toggle.textContent = collapsed ? "‹" : "›";
      document.body.classList.toggle("sidebar-collapsed", collapsed);
      if (state.map) setTimeout(() => state.map.resize(), 220);
    });
  } catch (err) {
    console.error(err);
    toast("خطا در راه‌اندازی سامانه: " + err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", init);
