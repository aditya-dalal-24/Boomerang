(() => {
  const state = {
    route: window.location.pathname || "/",
    merchant: {
      name: "BrightWave Mobile Accessories",
      slow_hours: "Tue to Thu, 2 PM to 5 PM",
      max_discount_percent: 10,
      payment_threshold: 1999,
      fee_rate: 0.4,
      currency_symbol: "₹",
      currency_code: "INR",
      locale: "en-IN",
    },
    activeChatId: null,
    lockTimer: null,
    customersCache: [],
  };

  const ROUTES = {
    "/": { title: "Dashboard", render: renderDashboard },
    "/products": { title: "Products", render: renderProducts },
    "/orders": { title: "Orders", render: renderOrders },
    "/customers": { title: "Customers", render: renderCustomers },
    "/chat": { title: "Sales Chat", render: renderChat },
    "/retention": { title: "Retention Engine", render: renderRetention },
    "/settings": { title: "Settings", render: renderSettings },
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtMoney(val) {
    const num = Number(val || 0);
    const m = state.merchant;
    try {
      return new Intl.NumberFormat(m.locale || "en-IN", {
        style: "currency",
        currency: m.currency_code || "INR",
        maximumFractionDigits: num % 1 === 0 ? 0 : 2,
      }).format(num);
    } catch (_) {
      return `${m.currency_symbol || "₹"}${num.toFixed(2)}`;
    }
  }

  function fmtDate(iso) {
    if (!iso) return "-";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    try {
      return new Intl.DateTimeFormat(state.merchant.locale || "en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
        hour12: true,
      }).format(d);
    } catch (_) {
      return d.toLocaleString();
    }
  }

  function fmtTimeOnly(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    try {
      return new Intl.DateTimeFormat(state.merchant.locale || "en-IN", {
        hour: "numeric",
        minute: "2-digit",
        hour12: true,
      }).format(d);
    } catch (_) {
      return d.toLocaleTimeString();
    }
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    let data = {};
    try {
      data = await res.json();
    } catch (_) {}
    if (!res.ok) {
      throw new Error(data.detail || `Request failed (${res.status})`);
    }
    return data;
  }

  function toast(msg, type = "info") {
    const root = document.getElementById("toastRoot");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  function showConfirm(title, message, confirmLabel = "Confirm", danger = true) {
    return new Promise((resolve) => {
      const root = document.getElementById("modalRoot");
      root.innerHTML = `
        <div class="modal-backdrop">
          <div class="modal">
            <h3 style="margin:0 0 8px;">${escapeHtml(title)}</h3>
            <p style="margin:0 0 18px;color:#475569;line-height:1.5;">${escapeHtml(message)}</p>
            <div style="display:flex;justify-content:flex-end;gap:8px;">
              <button class="btn btn-secondary" id="mCancel">Cancel</button>
              <button class="btn ${danger ? "btn-danger" : "btn-primary"}" id="mOk">${escapeHtml(confirmLabel)}</button>
            </div>
          </div>
        </div>
      `;
      const cleanup = (val) => {
        root.innerHTML = "";
        resolve(val);
      };
      document.getElementById("mCancel").onclick = () => cleanup(false);
      document.getElementById("mOk").onclick = () => cleanup(true);
    });
  }

  function closeDrawer() {
    document.getElementById("drawerRoot").innerHTML = "";
  }

  function updateMerchantHeader(m) {
    if (!m) return;
    state.merchant = m;
    const nameEl = document.getElementById("sidebarMerchantName");
    const slowEl = document.getElementById("topbarSlowHours");
    if (nameEl) nameEl.textContent = m.name;
    if (slowEl) slowEl.textContent = `Slow Hours: ${m.slow_hours}`;
  }

  function navigate(path) {
    const cleanPath = ROUTES[path] ? path : "/";
    if (window.location.pathname !== cleanPath) {
      window.history.pushState({}, "", cleanPath);
    }
    state.route = cleanPath;
    renderRoute();
  }

  function clearTimers() {
    if (state.lockTimer) {
      clearInterval(state.lockTimer);
      state.lockTimer = null;
    }
  }

  async function renderRoute() {
    clearTimers();
    closeDrawer();
    const routeObj = ROUTES[state.route] || ROUTES["/"];
    document.getElementById("pageTitle").textContent = routeObj.title;
    document.querySelectorAll("#sidebarNav .nav-item").forEach((a) => {
      a.classList.toggle("active", a.dataset.route === state.route);
    });
    const content = document.getElementById("pageContent");
    content.innerHTML = `<div class="card">Loading ${escapeHtml(routeObj.title)}...</div>`;
    try {
      await routeObj.render(content);
    } catch (err) {
      content.innerHTML = `<div class="card"><div class="form-error">${escapeHtml(err.message)}</div></div>`;
    }
  }

  // --- SVG Charts ---
  function renderRevenueBarChart(container, dailyData) {
    const width = 620;
    const height = 230;
    const padL = 56, padR = 16, padT = 18, padB = 34;
    const chartW = width - padL - padR;
    const chartH = height - padT - padB;
    const maxVal = Math.max(100, ...dailyData.map((d) => d.revenue));
    const barGap = 6;
    const barW = Math.max(10, chartW / Math.max(dailyData.length, 1) - barGap);

    const gridLines = [0, 0.25, 0.5, 0.75, 1].map((frac) => {
      const y = padT + chartH * (1 - frac);
      const val = Math.round(maxVal * frac);
      return `
        <line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3,3" />
        <text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="10" fill="#64748b">${escapeHtml(fmtMoney(val))}</text>
      `;
    }).join("");

    const bars = dailyData.map((d, i) => {
      const x = padL + i * (barW + barGap) + barGap / 2;
      const h = (d.revenue / maxVal) * chartH;
      const y = padT + chartH - h;
      const showLabel = i % 2 === 0 || i === dailyData.length - 1;
      return `
        <g class="chart-bar" data-tip="${escapeHtml(d.label)}: ${escapeHtml(fmtMoney(d.revenue))}">
          <rect x="${x}" y="${y}" width="${barW}" height="${Math.max(2, h)}" rx="4" fill="#2563eb" opacity="0.88" />
          ${showLabel ? `<text x="${x + barW / 2}" y="${height - 10}" text-anchor="middle" font-size="10" fill="#64748b">${escapeHtml(d.label)}</text>` : ""}
        </g>
      `;
    }).join("");

    container.innerHTML = `
      <div class="chart-wrap">
        <svg viewBox="0 0 ${width} ${height}" width="100%" height="225" role="img" aria-label="14-day revenue chart">
          ${gridLines}
          ${bars}
        </svg>
        <div class="chart-tooltip"></div>
      </div>
    `;
    attachSvgTooltips(container);
  }

  function renderChannelChart(container, channels) {
    const total = channels.reduce((acc, c) => acc + c.revenue, 0);
    const colors = ["#1d4ed8", "#0284c7", "#16a34a"];
    const maxRev = Math.max(100, ...channels.map((c) => c.revenue));

    const barsHtml = channels.map((c, idx) => {
      const pct = total > 0 ? ((c.revenue / total) * 100).toFixed(1) : "0.0";
      const y = 18 + idx * 58;
      const barMaxW = 280;
      const w = Math.max(4, (c.revenue / maxRev) * barMaxW);
      return `
        <g class="chart-bar" data-tip="${escapeHtml(c.label)}: ${escapeHtml(fmtMoney(c.revenue))} (${pct}%)">
          <text x="8" y="${y}" font-size="12" font-weight="600" fill="#0f172a">${escapeHtml(c.label)}</text>
          <text x="385" y="${y}" text-anchor="end" font-size="12" font-weight="600" fill="#0f172a">${escapeHtml(fmtMoney(c.revenue))} (${pct}%)</text>
          <rect x="8" y="${y + 8}" width="${barMaxW + 90}" height="18" rx="6" fill="#f1f5f9" />
          <rect x="8" y="${y + 8}" width="${w}" height="18" rx="6" fill="${colors[idx % colors.length]}" />
        </g>
      `;
    }).join("");

    container.innerHTML = `
      <div class="chart-wrap">
        <svg viewBox="0 0 400 200" width="100%" height="205" role="img" aria-label="Revenue by channel chart">
          ${barsHtml}
        </svg>
        <div class="chart-tooltip"></div>
      </div>
    `;
    attachSvgTooltips(container);
  }

  function attachSvgTooltips(container) {
    const wrap = container.querySelector(".chart-wrap");
    const tip = container.querySelector(".chart-tooltip");
    if (!wrap || !tip) return;
    wrap.querySelectorAll(".chart-bar").forEach((el) => {
      el.addEventListener("mousemove", (e) => {
        const rect = wrap.getBoundingClientRect();
        tip.textContent = el.dataset.tip;
        tip.style.display = "block";
        tip.style.left = `${Math.min(rect.width - 130, Math.max(8, e.clientX - rect.left + 10))}px`;
        tip.style.top = `${Math.max(4, e.clientY - rect.top - 28)}px`;
      });
      el.addEventListener("mouseleave", () => {
        tip.style.display = "none";
      });
    });
  }

  // --- 1. Dashboard ---
  async function renderDashboard(root) {
    const data = await api("/api/dashboard");
    updateMerchantHeader(data.merchant);
    const a = data.analytics;

    root.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Total Revenue</div>
          <div class="kpi-value">${escapeHtml(fmtMoney(a.total_revenue))}</div>
          <div class="kpi-sub">Paid &amp; delivered orders</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Total Orders</div>
          <div class="kpi-value">${a.total_orders}</div>
          <div class="kpi-sub">Non-cancelled orders</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Average Order Value</div>
          <div class="kpi-value">${escapeHtml(fmtMoney(a.average_order_value))}</div>
          <div class="kpi-sub">Across ${a.paid_orders_count} paid orders</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">AI Recovered Revenue</div>
          <div class="kpi-value">${escapeHtml(fmtMoney(a.ai_recovered_revenue))}</div>
          <div class="kpi-sub">Online sales agent orders</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Retention Revenue</div>
          <div class="kpi-value">${escapeHtml(fmtMoney(a.retention_revenue))}</div>
          <div class="kpi-sub">Redeemed slow-hour offers</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Repeat Customers</div>
          <div class="kpi-value">${a.repeat_customers}</div>
          <div class="kpi-sub">Customers with &gt;1 paid order</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Fees Paid</div>
          <div class="kpi-value">${escapeHtml(fmtMoney(a.fees_paid))}</div>
          <div class="kpi-sub">${a.fees_paid > 0 ? "Counter fee basis" : "No fees logged"}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Fees Reinvested</div>
          <div class="kpi-value">${escapeHtml(fmtMoney(a.fees_reinvested))}</div>
          <div class="kpi-sub">Approved comeback rewards</div>
        </div>
      </div>

      <div class="grid-3-2">
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">14-Day Revenue</h2>
            <span class="badge badge-blue">Database Live</span>
          </div>
          <div id="revChart"></div>
        </div>
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Revenue by Channel</h2>
            <span class="badge badge-info">SIMULATED</span>
          </div>
          <div id="channelChart"></div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Top Products</h2>
          </div>
          <table>
            <thead><tr><th>Product</th><th>Units</th><th>Revenue</th></tr></thead>
            <tbody>
              ${a.top_products.length ? a.top_products.map((p) => `
                <tr>
                  <td><strong>${escapeHtml(p.name)}</strong></td>
                  <td>${p.units}</td>
                  <td>${escapeHtml(fmtMoney(p.revenue))}</td>
                </tr>
              `).join("") : `<tr><td colspan="3" class="empty-state">No paid orders yet.</td></tr>`}
            </tbody>
          </table>
        </div>

        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Recent Orders</h2>
            <span class="badge badge-gray">All payments simulated</span>
          </div>
          <table>
            <thead><tr><th>Order</th><th>Customer</th><th>Source</th><th>Status</th><th>Total</th></tr></thead>
            <tbody>
              ${a.recent_orders.length ? a.recent_orders.map((o) => `
                <tr>
                  <td>#${o.id} <span class="badge badge-info">SIMULATED</span></td>
                  <td>${escapeHtml(o.customer_name)}</td>
                  <td>${escapeHtml(o.source)}</td>
                  <td>${statusBadge(o.status)}</td>
                  <td>${escapeHtml(fmtMoney(o.total))}</td>
                </tr>
              `).join("") : `<tr><td colspan="5" class="empty-state">No orders yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    renderRevenueBarChart(document.getElementById("revChart"), a.daily_revenue);
    renderChannelChart(document.getElementById("channelChart"), a.revenue_by_channel);
  }

  function statusBadge(st) {
    const map = {
      paid: "badge-green",
      delivered: "badge-blue",
      pending_payment: "badge-amber",
      cancelled: "badge-red",
      draft: "badge-amber",
      sent: "badge-blue",
      redeemed: "badge-green",
      expired: "badge-gray",
      rejected: "badge-red",
    };
    return `<span class="badge ${map[st] || "badge-gray"}">${escapeHtml(st.replace(/_/g, " "))}</span>`;
  }

  // --- 2. Products ---
  async function renderProducts(root) {
    const [{ products }, dash] = await Promise.all([api("/api/products"), api("/api/settings")]);
    updateMerchantHeader(dash.merchant);

    root.innerHTML = `
      <div class="card" style="margin-bottom:16px;">
        <div class="card-header">
          <h2 class="card-title">Add Product</h2>
        </div>
        <form id="addProductForm" class="form-grid">
          <div class="form-field">
            <label>Product Name</label>
            <input name="name" required placeholder="e.g. Fast Sync Adapter" />
          </div>
          <div class="form-field">
            <label>Category</label>
            <input name="category" required placeholder="e.g. Chargers" />
          </div>
          <div class="form-field">
            <label>Price (${escapeHtml(state.merchant.currency_symbol)})</label>
            <input name="price" type="number" step="0.01" min="1" required />
          </div>
          <div class="form-field">
            <label>Min Price (${escapeHtml(state.merchant.currency_symbol)})</label>
            <input name="min_price" type="number" step="0.01" min="1" required />
          </div>
          <div class="form-field">
            <label>Cost (${escapeHtml(state.merchant.currency_symbol)})</label>
            <input name="cost" type="number" step="0.01" min="0" required />
          </div>
          <div class="form-field">
            <label>Initial Stock</label>
            <input name="stock" type="number" min="0" required value="10" />
          </div>
          <div class="form-field" style="grid-column:1 / -1;">
            <label>Description</label>
            <input name="description" required placeholder="Short feature summary" />
          </div>
          <div class="form-field" style="grid-column:1 / -1;">
            <label>Search Aliases (comma separated)</label>
            <input name="aliases" placeholder="adapter, fast charger, wall plug" />
          </div>
          <div style="grid-column:1 / -1;display:flex;align-items:center;justify-content:space-between;">
            <div id="addProductErr" class="form-error"></div>
            <button type="submit" class="btn btn-primary" id="addProductBtn">Add Product</button>
          </div>
        </form>
      </div>

      <div class="card">
        <div class="card-header">
          <h2 class="card-title">Inventory (${products.length} items)</h2>
        </div>
        <table>
          <thead>
            <tr>
              <th>Product</th><th>Category</th><th>Price</th><th>Min Price</th>
              <th>Stock</th><th>Reserved</th><th>Available</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            ${products.length ? products.map((p) => {
              let badge = `<span class="badge badge-green">In stock</span>`;
              if (p.available === 0) badge = `<span class="badge badge-red">Out of stock</span>`;
              else if (p.stock <= 5) badge = `<span class="badge badge-amber">Low stock</span>`;
              return `
                <tr>
                  <td><strong>${escapeHtml(p.name)}</strong><div style="font-size:11px;color:#64748b;">${escapeHtml(p.description)}</div></td>
                  <td>${escapeHtml(p.category)}</td>
                  <td>${escapeHtml(fmtMoney(p.price))}</td>
                  <td>${escapeHtml(fmtMoney(p.min_price))}</td>
                  <td>
                    <div class="inline-stock">
                      <input type="number" min="0" value="${p.stock}" id="stk-${p.id}" />
                      <button class="btn btn-secondary btn-sm" data-save-stock="${p.id}">Save</button>
                    </div>
                  </td>
                  <td>${p.reserved}</td>
                  <td><strong>${p.available}</strong></td>
                  <td>${badge}</td>
                </tr>
              `;
            }).join("") : `<tr><td colspan="8" class="empty-state">No products found. Add one above.</td></tr>`}
          </tbody>
        </table>
      </div>
    `;

    document.getElementById("addProductForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errEl = document.getElementById("addProductErr");
      const btn = document.getElementById("addProductBtn");
      errEl.textContent = "";
      btn.disabled = true;
      btn.textContent = "Adding...";
      const fd = new FormData(e.target);
      try {
        await api("/api/products", {
          method: "POST",
          body: JSON.stringify({
            name: fd.get("name"),
            category: fd.get("category"),
            price: Number(fd.get("price")),
            min_price: Number(fd.get("min_price")),
            cost: Number(fd.get("cost")),
            stock: Number(fd.get("stock")),
            description: fd.get("description"),
            aliases: fd.get("aliases") || "",
          }),
        });
        toast("Product added.", "success");
        await renderProducts(root);
      } catch (err) {
        errEl.textContent = err.message;
        btn.disabled = false;
        btn.textContent = "Add Product";
      }
    });

    root.querySelectorAll("[data-save-stock]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.dataset.saveStock;
        const input = document.getElementById(`stk-${id}`);
        btn.disabled = true;
        btn.textContent = "...";
        try {
          await api(`/api/products/${id}/stock`, {
            method: "PATCH",
            body: JSON.stringify({ stock: Number(input.value) }),
          });
          toast("Stock updated.", "success");
          await renderProducts(root);
        } catch (err) {
          toast(err.message, "error");
          btn.disabled = false;
          btn.textContent = "Save";
        }
      });
    });
  }

  // --- 3. Orders ---
  async function renderOrders(root, statusFilter = "all", sourceFilter = "all") {
    const [{ orders }, sett] = await Promise.all([
      api(`/api/orders?status=${encodeURIComponent(statusFilter)}&source=${encodeURIComponent(sourceFilter)}`),
      api("/api/settings"),
    ]);
    updateMerchantHeader(sett.merchant);

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <h2 class="card-title">Orders (${orders.length})</h2>
            <span class="badge badge-info">All payments SIMULATED</span>
          </div>
          <div style="display:flex;gap:8px;align-items:center;">
            <select id="filterStatus">
              <option value="all" ${statusFilter === "all" ? "selected" : ""}>All Statuses</option>
              <option value="pending_payment" ${statusFilter === "pending_payment" ? "selected" : ""}>Pending Payment</option>
              <option value="paid" ${statusFilter === "paid" ? "selected" : ""}>Paid</option>
              <option value="delivered" ${statusFilter === "delivered" ? "selected" : ""}>Delivered</option>
              <option value="cancelled" ${statusFilter === "cancelled" ? "selected" : ""}>Cancelled</option>
            </select>
            <select id="filterSource">
              <option value="all" ${sourceFilter === "all" ? "selected" : ""}>All Sources</option>
              <option value="ai_agent" ${sourceFilter === "ai_agent" ? "selected" : ""}>AI Agent</option>
              <option value="counter" ${sourceFilter === "counter" ? "selected" : ""}>Counter</option>
              <option value="retention_offer" ${sourceFilter === "retention_offer" ? "selected" : ""}>Retention Offer</option>
            </select>
          </div>
        </div>
        <table>
          <thead>
            <tr><th>ID</th><th>Customer</th><th>Channel</th><th>Source</th><th>Status</th><th>Total</th><th>Date</th><th>Action</th></tr>
          </thead>
          <tbody>
            ${orders.length ? orders.map((o) => `
              <tr>
                <td>#${o.id}</td>
                <td>${escapeHtml(o.customer_name)}</td>
                <td>${escapeHtml(o.channel)}</td>
                <td>${escapeHtml(o.source)}</td>
                <td>${statusBadge(o.status)} <span class="badge badge-info">SIMULATED</span></td>
                <td><strong>${escapeHtml(fmtMoney(o.total))}</strong></td>
                <td>${escapeHtml(fmtDate(o.created_at))}</td>
                <td>
                  <button class="btn btn-secondary btn-sm" data-open-order="${o.id}">Details</button>
                </td>
              </tr>
            `).join("") : `<tr><td colspan="8" class="empty-state">No orders match these filters. <button class="btn btn-secondary btn-sm" id="clearOrderFilters">Reset filters</button></td></tr>`}
          </tbody>
        </table>
      </div>
    `;

    const stSel = document.getElementById("filterStatus");
    const srcSel = document.getElementById("filterSource");
    stSel.onchange = () => renderOrders(root, stSel.value, srcSel.value);
    srcSel.onchange = () => renderOrders(root, stSel.value, srcSel.value);
    const clr = document.getElementById("clearOrderFilters");
    if (clr) clr.onclick = () => renderOrders(root, "all", "all");

    root.querySelectorAll("[data-open-order]").forEach((btn) => {
      btn.onclick = () => {
        const order = orders.find((x) => String(x.id) === btn.dataset.openOrder);
        if (order) openOrderDrawer(order, () => renderOrders(root, stSel.value, srcSel.value));
      };
    });
  }

  function openOrderDrawer(order, onRefresh) {
    const drawer = document.getElementById("drawerRoot");
    drawer.innerHTML = `
      <div class="drawer-backdrop" id="drawerBackdrop">
        <div class="drawer">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
            <h3 style="margin:0;">Order #${order.id}</h3>
            <button class="btn btn-secondary btn-sm" id="closeDrawerBtn">Close</button>
          </div>
          <div style="display:flex;gap:8px;margin-bottom:12px;">
            ${statusBadge(order.status)}
            <span class="badge badge-info">SIMULATED PAYMENT</span>
          </div>
          <p style="margin:0 0 6px;"><strong>Customer:</strong> ${escapeHtml(order.customer_name)} (${escapeHtml(order.customer_phone)})</p>
          <p style="margin:0 0 6px;"><strong>Channel / Source:</strong> ${escapeHtml(order.channel)} / ${escapeHtml(order.source)}</p>
          <p style="margin:0 0 12px;"><strong>Created:</strong> ${escapeHtml(fmtDate(order.created_at))}</p>

          <table>
            <thead><tr><th>Item</th><th>Qty</th><th>Line Total</th></tr></thead>
            <tbody>
              ${order.items.map((it) => `
                <tr><td>${escapeHtml(it.product_name)}</td><td>${it.qty}</td><td>${escapeHtml(fmtMoney(it.line_total))}</td></tr>
              `).join("")}
            </tbody>
          </table>

          <div style="margin-top:12px;display:flex;justify-content:space-between;">
            <span>Discount: ${escapeHtml(fmtMoney(order.discount))}</span>
            <strong>Total: ${escapeHtml(fmtMoney(order.total))}</strong>
          </div>

          ${order.delivery ? `
            <div class="math-box">
              <strong>Delivery (${escapeHtml(order.delivery.partner)}):</strong> ${escapeHtml(order.delivery.status)}<br/>
              <strong>ETA:</strong> ${escapeHtml(order.delivery.eta)}
            </div>
          ` : ""}

          <div style="margin-top:18px;display:flex;gap:8px;flex-wrap:wrap;">
            ${order.status === "pending_payment" ? `<a class="btn btn-primary" href="/pay/${order.id}">Open Simulated Checkout</a>` : ""}
            ${order.status !== "cancelled" ? `<button class="btn btn-danger" id="cancelOrderBtn">Cancel Order</button>` : ""}
          </div>
        </div>
      </div>
    `;
    document.getElementById("closeDrawerBtn").onclick = closeDrawer;
    document.getElementById("drawerBackdrop").onclick = (e) => {
      if (e.target.id === "drawerBackdrop") closeDrawer();
    };
    const cancelBtn = document.getElementById("cancelOrderBtn");
    if (cancelBtn) {
      cancelBtn.onclick = async () => {
        const ok = await showConfirm(
          `Cancel Order #${order.id}?`,
          "Cancelling this order will restore reserved or deducted product stock.",
          "Cancel Order"
        );
        if (!ok) return;
        cancelBtn.disabled = true;
        try {
          await api(`/api/orders/${order.id}/cancel`, { method: "POST" });
          toast(`Order #${order.id} cancelled and stock restored.`, "success");
          closeDrawer();
          await onRefresh();
        } catch (err) {
          toast(err.message, "error");
          cancelBtn.disabled = false;
        }
      };
    }
  }

  // --- 4. Customers ---
  async function renderCustomers(root) {
    const [{ customers }, sett] = await Promise.all([api("/api/customers"), api("/api/settings")]);
    updateMerchantHeader(sett.merchant);
    state.customersCache = customers;

    root.innerHTML = `
      <div class="card">
        <div class="card-header">
          <h2 class="card-title">Customers (${customers.length})</h2>
        </div>
        <table>
          <thead><tr><th>Name</th><th>Phone</th><th>Total Spend</th><th>Visits</th><th>Last Visit</th><th>Segment</th></tr></thead>
          <tbody>
            ${customers.map((c) => `
              <tr>
                <td><strong>${escapeHtml(c.name)}</strong></td>
                <td>${escapeHtml(c.phone)}</td>
                <td>${escapeHtml(fmtMoney(c.spend))}</td>
                <td>${c.visits}</td>
                <td>${escapeHtml(fmtDate(c.last_visit))}</td>
                <td>
                  ${c.is_repeat ? `<span class="badge badge-green">Repeat</span>` : `<span class="badge badge-gray">Standard</span>`}
                  ${c.is_inactive ? `<span class="badge badge-amber">Inactive ${c.days_since_visit}d</span>` : ""}
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  // --- 5. Sales Chat ---
  async function renderChat(root) {
    const [{ conversations }, { customers }, sett] = await Promise.all([
      api("/api/chat/conversations"),
      api("/api/customers"),
      api("/api/settings"),
    ]);
    updateMerchantHeader(sett.merchant);
    state.customersCache = customers;

    if (!state.activeChatId || !conversations.some((c) => c.id === state.activeChatId)) {
      state.activeChatId = conversations.length ? conversations[0].id : null;
    }

    root.innerHTML = `
      <div class="chat-layout">
        <div class="chat-sidebar">
          <div class="chat-sidebar-top">
            <select id="chatCustomerPick">
              ${customers.map((c) => `<option value="${c.id}">${escapeHtml(c.name)}</option>`).join("")}
            </select>
            <button class="btn btn-primary" id="newChatBtn">New Conversation</button>
          </div>
          <div class="chat-list" id="chatConvList">
            ${conversations.map((c) => `
              <button class="chat-list-item ${c.id === state.activeChatId ? "active" : ""}" data-conv-id="${c.id}">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                  <strong style="font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(c.title)}</strong>
                  ${c.is_sample ? `<span class="badge badge-gray">Sample</span>` : ""}
                </div>
                <div style="font-size:11px;color:#64748b;margin-top:3px;">${escapeHtml(c.customer_name)} · ${escapeHtml(c.state)}</div>
              </button>
            `).join("")}
          </div>
        </div>

        <div class="chat-main" id="chatMainPanel">
          <div class="empty-state">Select or start a conversation.</div>
        </div>
      </div>
    `;

    document.getElementById("newChatBtn").onclick = async () => {
      const custId = Number(document.getElementById("chatCustomerPick").value);
      const btn = document.getElementById("newChatBtn");
      btn.disabled = true;
      try {
        const res = await api("/api/chat/start", {
          method: "POST",
          body: JSON.stringify({ customer_id: custId }),
        });
        state.activeChatId = res.conversation.id;
        await renderChat(root);
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
      }
    };

    root.querySelectorAll("[data-conv-id]").forEach((btn) => {
      btn.onclick = async () => {
        state.activeChatId = Number(btn.dataset.convId);
        root.querySelectorAll("[data-conv-id]").forEach((b) => b.classList.toggle("active", b === btn));
        await loadActiveConversation(root);
      };
    });

    if (state.activeChatId) {
      await loadActiveConversation(root);
    }
  }

  function linkifyPayUrl(text) {
    const escaped = escapeHtml(text);
    return escaped.replace(/(\/pay\/\d+)/g, `<a href="$1" style="color:#1d4ed8;font-weight:600;text-decoration:underline;">$1</a>`);
  }

  function chipsForState(conv) {
    if (conv.state === "ORDER_CREATED") return [];
    if (conv.state === "AWAITING_CONFIRMATION") {
      return ["confirm", "haan", "discount do", "cancel"];
    }
    if (conv.state === "NEGOTIATION") {
      return ["ok", "more discount", "50% discount", "nahi chahiye"];
    }
    if (conv.state === "PRODUCT_SELECTED") {
      return ["1", "2", "0", "999", "65W GaN Dual-Port Charger"];
    }
    return [
      "65W GaN Dual-Port Charger",
      "Tempered glass chahiye",
      "3-in-1 Multi Braided Cable",
      "10000mAh Power Bank",
    ];
  }

  async function loadActiveConversation(root) {
    clearTimers();
    const panel = document.getElementById("chatMainPanel");
    if (!panel || !state.activeChatId) return;
    const { conversation: conv } = await api(`/api/chat/${state.activeChatId}`);

    const chips = chipsForState(conv);
    const lockHtml = conv.lock
      ? `<span class="badge badge-amber" id="lockCountdown" data-rem="${conv.lock.remaining_seconds}">Lock: --:--</span>`
      : "";
    const orderHtml = conv.order
      ? `<a class="btn btn-primary btn-sm" href="${conv.order.pay_url}">Open Pay Page (#${conv.order.id} · ${escapeHtml(conv.order.status)})</a>`
      : "";

    panel.innerHTML = `
      <div class="chat-header">
        <div>
          <strong>${escapeHtml(conv.customer_name)}</strong>
          <span class="badge badge-blue" style="margin-left:6px;">${escapeHtml(conv.state)}</span>
          ${conv.product_name ? `<span style="font-size:12px;color:#64748b;margin-left:6px;">${escapeHtml(conv.product_name)} × ${conv.qty}</span>` : ""}
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          ${lockHtml}
          ${orderHtml}
        </div>
      </div>

      <div class="chat-messages" id="chatMessages">
        ${conv.messages.map((m) => `
          <div class="msg-row ${escapeHtml(m.sender)}">
            <div class="msg-bubble">${linkifyPayUrl(m.text)}</div>
            <div class="msg-time">${escapeHtml(m.sender)} · ${escapeHtml(fmtTimeOnly(m.created_at))}</div>
          </div>
        `).join("")}
      </div>

      ${chips.length ? `
        <div class="chat-chips">
          ${chips.map((c) => `<button type="button" class="chip" data-chip="${escapeHtml(c)}">${escapeHtml(c)}</button>`).join("")}
        </div>
      ` : ""}

      <form class="chat-input-bar" id="chatSendForm">
        <input id="chatMsgInput" placeholder="Type message in English or Hinglish..." autocomplete="off" />
        <button type="submit" class="btn btn-primary" id="chatSendBtn">Send</button>
      </form>
    `;

    const msgBox = document.getElementById("chatMessages");
    msgBox.scrollTop = msgBox.scrollHeight;

    const cdEl = document.getElementById("lockCountdown");
    if (cdEl) {
      let rem = Number(cdEl.dataset.rem || 0);
      const renderTick = () => {
        const mm = String(Math.floor(rem / 60)).padStart(2, "0");
        const ss = String(rem % 60).padStart(2, "0");
        cdEl.textContent = `15m Lock: ${mm}:${ss}`;
      };
      renderTick();
      state.lockTimer = setInterval(async () => {
        rem -= 1;
        if (rem <= 0) {
          clearTimers();
          await loadActiveConversation(root);
          return;
        }
        renderTick();
      }, 1000);
    }

    const sendMsg = async (text) => {
      const inp = document.getElementById("chatMsgInput");
      const btn = document.getElementById("chatSendBtn");
      if (!text.trim()) return;
      btn.disabled = true;
      inp.disabled = true;
      try {
        await api("/api/chat/message", {
          method: "POST",
          body: JSON.stringify({ conversation_id: conv.id, message: text }),
        });
        await renderChat(root);
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
        inp.disabled = false;
      }
    };

    document.getElementById("chatSendForm").addEventListener("submit", (e) => {
      e.preventDefault();
      sendMsg(document.getElementById("chatMsgInput").value);
    });

    panel.querySelectorAll("[data-chip]").forEach((chip) => {
      chip.onclick = () => sendMsg(chip.dataset.chip);
    });
  }

  // --- 6. Retention ---
  async function renderRetention(root) {
    const [{ customers }, { customers: inactive }, { offers }, { outbox }, sett] = await Promise.all([
      api("/api/customers"),
      api("/api/customers/inactive"),
      api("/api/offers"),
      api("/api/outbox"),
      api("/api/settings"),
    ]);
    updateMerchantHeader(sett.merchant);
    const m = sett.merchant;

    const draftOffers = offers.filter((o) => o.status === "draft");
    const sentOffers = offers.filter((o) => o.status === "sent");

    // Helper for next slow-hour local datetime string
    function computeNextSlowDatetime() {
      const allowed = (m.slow_days || "1,2,3").split(",").map((x) => Number(x.trim()));
      const d = new Date();
      for (let i = 0; i < 8; i++) {
        const cand = new Date(d.getTime() + i * 86400000);
        // JS getDay(): 0=Sun..6=Sat -> Python weekday(): (getDay()+6)%7
        const pyDay = (cand.getDay() + 6) % 7;
        if (allowed.includes(pyDay)) {
          cand.setHours(m.slow_start_hour ?? 14, 30, 0, 0);
          const pad = (n) => String(n).padStart(2, "0");
          return `${cand.getFullYear()}-${pad(cand.getMonth() + 1)}-${pad(cand.getDate())}T${pad(cand.getHours())}:${pad(cand.getMinutes())}`;
        }
      }
      return "";
    }

    root.innerHTML = `
      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Counter Payment Simulator</h2>
            <span class="badge badge-info">SIMULATED</span>
          </div>
          <form id="counterPayForm" class="form-grid">
            <div class="form-field">
              <label>Customer</label>
              <select name="customer_id">
                ${customers.map((c) => `<option value="${c.id}">${escapeHtml(c.name)}</option>`).join("")}
              </select>
            </div>
            <div class="form-field">
              <label>Bill Amount (${escapeHtml(m.currency_symbol)})</label>
              <input name="amount" id="counterAmtInput" type="number" step="0.01" min="1" value="2500" required />
            </div>
            <div class="form-field" style="grid-column:1 / -1;">
              <label>Items Purchased</label>
              <input name="items" value="Counter Accessory Bundle" required />
            </div>
            <div style="grid-column:1 / -1;" class="math-box" id="counterMathBox"></div>
            <div style="grid-column:1 / -1;display:flex;justify-content:space-between;align-items:center;">
              <div id="counterErr" class="form-error"></div>
              <button type="submit" class="btn btn-primary" id="counterPayBtn">Record Counter Payment</button>
            </div>
          </form>
        </div>

        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Redemption Simulator</h2>
          </div>
          ${sentOffers.length ? `
            <form id="redeemForm" class="form-grid">
              <div class="form-field" style="grid-column:1 / -1;">
                <label>Sent Offer</label>
                <select name="offer_id">
                  ${sentOffers.map((o) => `<option value="${o.id}">Offer #${o.id} · ${escapeHtml(o.customer_name)} (${escapeHtml(fmtMoney(o.reward))} off)</option>`).join("")}
                </select>
              </div>
              <div class="form-field">
                <label>New Bill Amount (${escapeHtml(m.currency_symbol)})</label>
                <input name="bill_amount" type="number" step="0.01" min="1" value="800" required />
              </div>
              <div class="form-field">
                <label>Redemption Time</label>
                <input name="redeem_time" id="redeemTimeInput" type="datetime-local" value="${computeNextSlowDatetime()}" required />
              </div>
              <div style="grid-column:1 / -1;display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
                <button type="button" class="btn btn-secondary btn-sm" id="presetSlowBtn">Set Valid Slow Hour</button>
                <button type="button" class="btn btn-secondary btn-sm" id="presetOutsideBtn">Set Outside Slow Hour (10 AM)</button>
                <button type="submit" class="btn btn-success" id="redeemBtn" style="margin-left:auto;">Redeem Offer</button>
              </div>
              <div id="redeemMsg" style="grid-column:1 / -1;"></div>
            </form>
          ` : `<div class="empty-state">No active 'sent' offers yet. Approve a draft offer below first.</div>`}
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Pending Offer Approvals (${draftOffers.length})</h2>
          </div>
          <table>
            <thead><tr><th>Customer</th><th>Fee</th><th>Reward</th><th>Validity</th><th>Action</th></tr></thead>
            <tbody>
              ${draftOffers.length ? draftOffers.map((o) => `
                <tr>
                  <td><strong>${escapeHtml(o.customer_name)}</strong></td>
                  <td>${escapeHtml(fmtMoney(o.fee_amount))}</td>
                  <td><strong>${escapeHtml(fmtMoney(o.reward))}</strong></td>
                  <td style="font-size:12px;">${escapeHtml(o.validity_text)}</td>
                  <td>
                    <div style="display:flex;gap:6px;">
                      <button class="btn btn-primary btn-sm" data-approve-offer="${o.id}">Approve &amp; Send</button>
                      <button class="btn btn-danger btn-sm" data-reject-offer="${o.id}">Reject</button>
                    </div>
                  </td>
                </tr>
              `).join("") : `<tr><td colspan="5" class="empty-state">No draft offers waiting.</td></tr>`}
            </tbody>
          </table>
        </div>

        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Inactive Customers (30+ Days)</h2>
          </div>
          <table>
            <thead><tr><th>Customer</th><th>Last Visit</th><th>Days Away</th><th>Action</th></tr></thead>
            <tbody>
              ${inactive.length ? inactive.map((c) => `
                <tr>
                  <td><strong>${escapeHtml(c.name)}</strong><div style="font-size:11px;color:#64748b;">${escapeHtml(c.phone)}</div></td>
                  <td>${escapeHtml(fmtDate(c.last_visit))}</td>
                  <td><span class="badge badge-amber">${c.days_inactive}d</span></td>
                  <td><button class="btn btn-secondary btn-sm" data-winback="${c.id}">Generate win-back offer</button></td>
                </tr>
              `).join("") : `<tr><td colspan="4" class="empty-state">No inactive customers over 30 days.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header"><h2 class="card-title">Offer History</h2></div>
          <table>
            <thead><tr><th>ID</th><th>Customer</th><th>Reward</th><th>Status</th><th>Validity</th></tr></thead>
            <tbody>
              ${offers.map((o) => `
                <tr>
                  <td>#${o.id}</td>
                  <td>${escapeHtml(o.customer_name)}</td>
                  <td>${escapeHtml(fmtMoney(o.reward))}</td>
                  <td>${statusBadge(o.status)}</td>
                  <td style="font-size:12px;">${escapeHtml(o.validity_text)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>

        <div class="card">
          <div class="card-header">
            <h2 class="card-title">Simulated Outbox (Demo Chat)</h2>
          </div>
          <table>
            <thead><tr><th>Customer</th><th>Channel</th><th>Message</th><th>Sent</th></tr></thead>
            <tbody>
              ${outbox.length ? outbox.map((msg) => `
                <tr>
                  <td><strong>${escapeHtml(msg.customer_name)}</strong></td>
                  <td><span class="badge badge-info">${escapeHtml(msg.channel)}</span></td>
                  <td style="font-size:12px;">${escapeHtml(msg.text)}</td>
                  <td style="font-size:12px;">${escapeHtml(fmtDate(msg.created_at))}</td>
                </tr>
              `).join("") : `<tr><td colspan="4" class="empty-state">No outbox messages sent yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    const amtInp = document.getElementById("counterAmtInput");
    const mathBox = document.getElementById("counterMathBox");
    const updateMath = () => {
      const amt = Number(amtInp.value || 0);
      if (amt > m.payment_threshold) {
        const fee = +(amt * (m.fee_rate / 100)).toFixed(2);
        const rew = +(fee * 10).toFixed(2);
        mathBox.innerHTML = `
          <strong>Threshold Met (&gt; ${escapeHtml(fmtMoney(m.payment_threshold))}):</strong><br/>
          Processing Fee (${m.fee_rate}%): <strong>${escapeHtml(fmtMoney(fee))}</strong> &rarr;
          Comeback Reward (capped at 10&times; fee): <strong>${escapeHtml(fmtMoney(rew))}</strong><br/>
          Draft offer validity: ${escapeHtml(m.slow_hours)}, next 14 days.
        `;
      } else {
        mathBox.innerHTML = `Amount &le; threshold (${escapeHtml(fmtMoney(m.payment_threshold))}). Counter sale will be recorded without generating a retention offer.`;
      }
    };
    updateMath();
    amtInp.addEventListener("input", updateMath);

    document.getElementById("counterPayForm").onsubmit = async (e) => {
      e.preventDefault();
      const btn = document.getElementById("counterPayBtn");
      const errEl = document.getElementById("counterErr");
      errEl.textContent = "";
      btn.disabled = true;
      const fd = new FormData(e.target);
      try {
        const res = await api("/api/counter-payment", {
          method: "POST",
          body: JSON.stringify({
            customer_id: Number(fd.get("customer_id")),
            amount: Number(fd.get("amount")),
            items: fd.get("items"),
          }),
        });
        toast(
          res.triggered_offer
            ? `Payment recorded. Draft offer #${res.offer.id} (${fmtMoney(res.reward)}) created!`
            : "Counter payment recorded (below offer threshold).",
          "success"
        );
        await renderRetention(root);
      } catch (err) {
        errEl.textContent = err.message;
        btn.disabled = false;
      }
    };

    root.querySelectorAll("[data-approve-offer]").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await api(`/api/offers/${btn.dataset.approveOffer}/approve`, { method: "POST" });
          toast("Offer approved and queued in Demo Chat outbox.", "success");
          await renderRetention(root);
        } catch (err) {
          toast(err.message, "error");
          btn.disabled = false;
        }
      };
    });

    root.querySelectorAll("[data-reject-offer]").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await api(`/api/offers/${btn.dataset.rejectOffer}/reject`, { method: "POST" });
          toast("Offer rejected.", "info");
          await renderRetention(root);
        } catch (err) {
          toast(err.message, "error");
          btn.disabled = false;
        }
      };
    });

    root.querySelectorAll("[data-winback]").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await api("/api/offers/winback", {
            method: "POST",
            body: JSON.stringify({ customer_id: Number(btn.dataset.winback) }),
          });
          toast("Win-back draft offer generated!", "success");
          await renderRetention(root);
        } catch (err) {
          toast(err.message, "error");
          btn.disabled = false;
        }
      };
    });

    const redeemForm = document.getElementById("redeemForm");
    if (redeemForm) {
      document.getElementById("presetSlowBtn").onclick = () => {
        document.getElementById("redeemTimeInput").value = computeNextSlowDatetime();
      };
      document.getElementById("presetOutsideBtn").onclick = () => {
        const d = new Date();
        const pad = (n) => String(n).padStart(2, "0");
        document.getElementById("redeemTimeInput").value = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T10:00`;
      };
      redeemForm.onsubmit = async (e) => {
        e.preventDefault();
        const btn = document.getElementById("redeemBtn");
        const msgBox = document.getElementById("redeemMsg");
        msgBox.innerHTML = "";
        btn.disabled = true;
        const fd = new FormData(e.target);
        try {
          const res = await api(`/api/offers/${fd.get("offer_id")}/redeem`, {
            method: "POST",
            body: JSON.stringify({
              bill_amount: Number(fd.get("bill_amount")),
              redeem_time: fd.get("redeem_time"),
            }),
          });
          toast(`Offer redeemed! Counter order #${res.order_id} created (${fmtMoney(res.net_total)}).`, "success");
          await renderRetention(root);
        } catch (err) {
          msgBox.innerHTML = `<div class="form-error">${escapeHtml(err.message)}</div>`;
          btn.disabled = false;
        }
      };
    }
  }

  // --- 7. Settings ---
  async function renderSettings(root) {
    const { merchant: m } = await api("/api/settings");
    updateMerchantHeader(m);
    const dayLabels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const selectedDays = new Set((m.slow_days || "").split(",").map((d) => Number(d.trim())));

    root.innerHTML = `
      <div class="card" style="max-width:760px;">
        <div class="card-header">
          <h2 class="card-title">Merchant Rules &amp; Locale Settings</h2>
        </div>
        <form id="settingsForm" class="form-grid">
          <div class="form-field">
            <label>Shop Name</label>
            <input name="name" value="${escapeHtml(m.name)}" required />
          </div>
          <div class="form-field">
            <label>Address</label>
            <input name="address" value="${escapeHtml(m.address)}" required />
          </div>
          <div class="form-field" style="grid-column:1 / -1;">
            <label>Slow Days</label>
            <div class="days-checks">
              ${dayLabels.map((lbl, idx) => `
                <label class="day-pill">
                  <input type="checkbox" name="slow_day" value="${idx}" ${selectedDays.has(idx) ? "checked" : ""} />
                  ${lbl}
                </label>
              `).join("")}
            </div>
          </div>
          <div class="form-field">
            <label>Slow Hours Start (0–23)</label>
            <input name="slow_start_hour" type="number" min="0" max="23" value="${m.slow_start_hour}" required />
          </div>
          <div class="form-field">
            <label>Slow Hours End (1–24)</label>
            <input name="slow_end_hour" type="number" min="1" max="24" value="${m.slow_end_hour}" required />
          </div>
          <div class="form-field">
            <label>Max Discount (%)</label>
            <input name="max_discount_percent" type="number" step="0.5" min="0" max="50" value="${m.max_discount_percent}" required />
          </div>
          <div class="form-field">
            <label>Counter Offer Threshold</label>
            <input name="payment_threshold" type="number" step="1" min="0" value="${m.payment_threshold}" required />
          </div>
          <div class="form-field">
            <label>Processing Fee Rate (%)</label>
            <input name="fee_rate" type="number" step="0.1" min="0" max="10" value="${m.fee_rate}" required />
          </div>
          <div class="form-field">
            <label>Currency Symbol</label>
            <input name="currency_symbol" value="${escapeHtml(m.currency_symbol)}" required />
          </div>
          <div class="form-field">
            <label>Currency Code</label>
            <input name="currency_code" value="${escapeHtml(m.currency_code)}" required />
          </div>
          <div class="form-field">
            <label>Locale</label>
            <input name="locale" value="${escapeHtml(m.locale)}" required />
          </div>
          <div style="grid-column:1 / -1;display:flex;justify-content:space-between;align-items:center;margin-top:8px;">
            <div id="settingsErr" class="form-error"></div>
            <div style="display:flex;gap:10px;">
              <button type="button" class="btn btn-danger" id="resetDemoBtn">Reset Demo Data</button>
              <button type="submit" class="btn btn-primary" id="saveSettingsBtn">Save Settings</button>
            </div>
          </div>
        </form>
      </div>
    `;

    document.getElementById("settingsForm").onsubmit = async (e) => {
      e.preventDefault();
      const errEl = document.getElementById("settingsErr");
      const btn = document.getElementById("saveSettingsBtn");
      errEl.textContent = "";
      btn.disabled = true;
      const fd = new FormData(e.target);
      const days = fd.getAll("slow_day").join(",");
      try {
        const res = await api("/api/settings", {
          method: "PUT",
          body: JSON.stringify({
            name: fd.get("name"),
            address: fd.get("address"),
            slow_days: days,
            slow_start_hour: Number(fd.get("slow_start_hour")),
            slow_end_hour: Number(fd.get("slow_end_hour")),
            max_discount_percent: Number(fd.get("max_discount_percent")),
            payment_threshold: Number(fd.get("payment_threshold")),
            fee_rate: Number(fd.get("fee_rate")),
            currency_symbol: fd.get("currency_symbol"),
            currency_code: fd.get("currency_code"),
            locale: fd.get("locale"),
          }),
        });
        updateMerchantHeader(res.merchant);
        toast("Settings saved.", "success");
        await renderSettings(root);
      } catch (err) {
        errEl.textContent = err.message;
        btn.disabled = false;
      }
    };

    document.getElementById("resetDemoBtn").onclick = async () => {
      const ok = await showConfirm(
        "Reset Demo Data?",
        "This will wipe all changes and restore the original seeded merchant, products, customers, orders, chats, and offers.",
        "Reset Demo Data"
      );
      if (!ok) return;
      const btn = document.getElementById("resetDemoBtn");
      btn.disabled = true;
      try {
        const res = await api("/api/demo/reset", { method: "POST" });
        updateMerchantHeader(res.merchant);
        state.activeChatId = null;
        toast("Demo database restored to initial seed.", "success");
        await renderSettings(root);
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
      }
    };
  }

  // --- Boot ---
  document.querySelectorAll("#sidebarNav .nav-item").forEach((a) => {
    a.addEventListener("click", (e) => {
      e.preventDefault();
      navigate(a.dataset.route);
    });
  });

  window.addEventListener("popstate", () => {
    state.route = window.location.pathname || "/";
    renderRoute();
  });

  renderRoute();
})();
