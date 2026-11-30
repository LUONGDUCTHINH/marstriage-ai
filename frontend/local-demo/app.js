
"use strict";

const $ = id => document.getElementById(id);
const EXPECTED_FILES = [
  "entropy.npy", "entropy_preview.png", "input_resized.png",
  "mask_color.png", "mask_ids.png", "overlay.png", "result.json"
];
const LAST_JOB = "marstriage.demo.lastJob";
const PENDING_UPLOAD = "marstriage.demo.pendingUpload";
const PKCE_KEY = "marstriage.demo.pkce";

let config;
let tokens = null;
let expiresAt = 0;
let busy = false;
let stopRequested = false;
let objectURLs = [];

function status(message) {
  $("status").textContent = message;
}

function controls() {
  $("upload").disabled = !tokens || busy;
  $("resume").disabled = !tokens || busy;
  $("stop").disabled = !busy;
  $("login").hidden = Boolean(tokens);
  $("logout").hidden = !tokens;
}

function clearResults() {
  for (const url of objectURLs) URL.revokeObjectURL(url);
  objectURLs = [];
  $("images").replaceChildren();
  $("downloads").replaceChildren();
}

function blobURL(blob) {
  const url = URL.createObjectURL(blob);
  objectURLs.push(url);
  return url;
}

function hex(bytes) {
  return Array.from(new Uint8Array(bytes), x =>
    x.toString(16).padStart(2, "0")
  ).join("");
}

async function sha256(bytes) {
  return hex(await crypto.subtle.digest("SHA-256", bytes));
}

function base64url(bytes) {
  return btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomString() {
  return base64url(crypto.getRandomValues(new Uint8Array(32)));
}

async function fetchTimed(url, options = {}, timeout = 35000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    return await fetch(url, {
      ...options,
      signal: controller.signal,
      credentials: "omit",
      redirect: "error",
      cache: "no-store"
    });
  } catch {
    // Do not display signed URLs or tokens in error messages.
    throw new Error("Không kết nối được hoặc request hết thời gian chờ.");
  } finally {
    clearTimeout(timer);
  }
}

function acceptTokens(data) {
  if (
    typeof data.access_token !== "string" ||
    !Number.isFinite(data.expires_in) ||
    data.expires_in <= 0
  ) {
    throw new Error("Cognito trả token không hợp lệ.");
  }

  tokens = {
    access_token: data.access_token,
    refresh_token: data.refresh_token || tokens?.refresh_token
  };
  expiresAt = Date.now() + data.expires_in * 1000;
  controls();
}

async function tokenRequest(parameters) {
  const response = await fetchTimed(
    config.domain_url + "/oauth2/token",
    {
      method: "POST",
      headers: {"Content-Type": "application/x-www-form-urlencoded"},
      body: new URLSearchParams(parameters)
    }
  );

  if (!response.ok) {
    throw new Error(
      `Cognito token endpoint: HTTP ${response.status}. Đăng nhập lại.`
    );
  }
  return response.json();
}

async function ensureToken() {
  if (!tokens) throw new Error("Bạn cần đăng nhập.");

  if (Date.now() < expiresAt - 60000) return;

  if (!tokens.refresh_token) {
    tokens = null;
    controls();
    throw new Error("Phiên hết hạn. Đăng nhập lại.");
  }

  try {
    acceptTokens(await tokenRequest({
      grant_type: "refresh_token",
      client_id: config.client_id,
      refresh_token: tokens.refresh_token
    }));
  } catch {
    tokens = null;
    $("identity").textContent = "Phiên đã hết hạn";
    controls();
    throw new Error("Không gia hạn được phiên. Đăng nhập lại.");
  }
}

async function api(method, path, body) {
  await ensureToken();

  const response = await fetchTimed(config.api_base_url + path, {
    method,
    headers: {
      "Authorization": "Bearer " + tokens.access_token,
      "Content-Type": "application/json"
    },
    body: body === undefined ? undefined : JSON.stringify(body)
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(
      `API HTTP ${response.status}: ${data.message || "Request thất bại"}`
    );
  }
  return data;
}

async function login() {
  const verifier = randomString();
  const state = randomString();
  const challenge = base64url(
    await crypto.subtle.digest(
      "SHA-256",
      new TextEncoder().encode(verifier)
    )
  );

  sessionStorage.setItem(PKCE_KEY, JSON.stringify({
    verifier, state, created: Date.now()
  }));

  const url = new URL(config.domain_url + "/oauth2/authorize");
  url.search = new URLSearchParams({
    response_type: "code",
    client_id: config.client_id,
    redirect_uri: config.redirect_uri,
    scope: config.scopes.join(" "),
    state,
    code_challenge: challenge,
    code_challenge_method: "S256"
  }).toString();

  window.location.assign(url);
}

async function finishLogin() {
  const query = new URLSearchParams(window.location.search);
  const code = query.get("code");
  const returnedState = query.get("state");
  const authError = query.get("error");

  // Remove authorization code from the address bar immediately.
  history.replaceState({}, "", "/");

  const saved = JSON.parse(sessionStorage.getItem(PKCE_KEY) || "null");
  sessionStorage.removeItem(PKCE_KEY);

  if (authError) throw new Error("Cognito chưa hoàn tất đăng nhập.");

  if (
    !code || !saved || returnedState !== saved.state ||
    Date.now() - saved.created > 15 * 60 * 1000
  ) {
    throw new Error("Phiên đăng nhập không hợp lệ hoặc hết hạn. Bấm đăng nhập lại.");
  }

  acceptTokens(await tokenRequest({
    grant_type: "authorization_code",
    client_id: config.client_id,
    redirect_uri: config.redirect_uri,
    code,
    code_verifier: saved.verifier
  }));

  const response = await fetchTimed(config.domain_url + "/oauth2/userInfo", {
    headers: {"Authorization": "Bearer " + tokens.access_token}
  });

  if (!response.ok) throw new Error("Không đọc được danh tính đăng nhập.");

  const user = await response.json();
  if (!user.sub) throw new Error("Danh tính không có sub.");

  $("identity").textContent = user.email || "Đã đăng nhập";
  status("Đăng nhập thành công. Chọn ảnh để tạo job.");
}

async function logout() {
  const refresh = tokens?.refresh_token;
  tokens = null;
  clearResults();
  controls();
  sessionStorage.removeItem(PKCE_KEY);

  // Best-effort revocation; hosted UI session is cleared by /logout.
  if (refresh) {
    try {
      await fetchTimed(config.domain_url + "/oauth2/revoke", {
        method: "POST",
        headers: {"Content-Type": "application/x-www-form-urlencoded"},
        body: new URLSearchParams({
          token: refresh,
          client_id: config.client_id
        })
      }, 10000);
    } catch {
      // Continue clearing the hosted UI session.
    }
  }

  const url = new URL(config.domain_url + "/logout");
  url.search = new URLSearchParams({
    client_id: config.client_id,
    logout_uri: config.logout_uri
  }).toString();

  window.location.assign(url);
}

function validateObjectURL(value) {
  const url = new URL(value);
  if (
    url.protocol !== "https:" ||
    !config.object_hosts.includes(url.hostname)
  ) {
    throw new Error("S3 URL không thuộc bucket đã cấu hình.");
  }
  return url.href;
}

async function upload() {
  clearResults();

  const file = $("file").files[0];
  if (!file) throw new Error("Chọn ảnh trước.");

  if (
    !["image/png", "image/jpeg"].includes(file.type) ||
    file.size < 1 || file.size > 10 * 1024 * 1024
  ) {
    throw new Error("Cần ảnh PNG/JPEG, tối đa 10 MiB.");
  }

  const bitmap = await createImageBitmap(file);
  const valid = (
    bitmap.width === bitmap.height &&
    bitmap.width <= 4096 &&
    bitmap.width > 0
  );
  bitmap.close();

  if (!valid) throw new Error("Ảnh phải vuông, tối đa 4096 × 4096.");

  const bytes = await file.arrayBuffer();
  const digest = await sha256(bytes);
  const previous = JSON.parse(
    localStorage.getItem(PENDING_UPLOAD) || "null"
  );

  // Reuse the same request ID when retrying the same pending upload.
  const requestId = (
    previous?.sha256 === digest &&
    previous?.size_bytes === file.size &&
    previous?.content_type === file.type
  ) ? previous.request_id : crypto.randomUUID().replaceAll("-", "");

  const metadata = {
    request_id: requestId,
    content_type: file.type,
    size_bytes: file.size,
    sha256: digest
  };

  localStorage.setItem(PENDING_UPLOAD, JSON.stringify(metadata));
  $("job").value = requestId;
  localStorage.setItem(LAST_JOB, requestId);

  status("Đang tạo job…");
  const created = await api("POST", "/jobs", metadata);

  if (created.job_id !== requestId) {
    throw new Error("Job ID trả về không khớp.");
  }

  if (created.status === "UPLOAD_PENDING") {
    if (!created.upload?.url || !created.upload?.headers) {
      throw new Error("API không trả thông tin upload.");
    }

    // The browser sets Content-Length itself.
    const headers = {};
    for (const [name, value] of Object.entries(created.upload.headers)) {
      if (name.toLowerCase() !== "content-length") headers[name] = value;
    }

    status(`Job: ${requestId}\nĐang upload ảnh lên S3…`);

    const response = await fetchTimed(
      validateObjectURL(created.upload.url),
      {method: "PUT", headers, body: file},
      120000
    );

    // 412 may mean a prior upload succeeded. complete-upload validates it.
    if (!response.ok && response.status !== 412) {
      throw new Error(`Upload S3 thất bại: HTTP ${response.status}`);
    }

    await api("POST", `/jobs/${requestId}/complete-upload`, {});
  }

  localStorage.removeItem(PENDING_UPLOAD);
  await monitor(requestId);
}

async function monitor(jobId) {
  if (!/^[0-9a-f]{32}$/.test(jobId)) {
    throw new Error("Job ID phải gồm 32 ký tự hex viết thường.");
  }

  localStorage.setItem(LAST_JOB, jobId);
  const deadline = Date.now() + 20 * 60 * 1000;

  while (!stopRequested && Date.now() < deadline) {
    const job = await api("GET", `/jobs/${jobId}`);
    status(`Job: ${jobId}\nTrạng thái: ${job.status}`);

    if (job.status === "SUCCEEDED") {
      await showResults(jobId);
      return;
    }

    if (job.status === "FAILED") {
      throw new Error("Job FAILED. Cần kiểm tra worker log trước khi chạy lại.");
    }

    if (job.status === "UPLOAD_PENDING") {
      throw new Error(
        "Upload chưa xác nhận. Chọn lại đúng ảnh rồi bấm Upload và xử lý."
      );
    }

    await new Promise(resolve => setTimeout(resolve, 10000));
  }

  status(
    `Job: ${jobId}\nĐã dừng theo dõi trên trình duyệt. ` +
    "Bấm Xem / tiếp tục theo dõi để kiểm tra lại."
  );
}

async function showResults(jobId) {
  clearResults();

  const result = await api("GET", `/jobs/${jobId}/results`);
  const names = Object.keys(result.files || {}).sort();

  if (
    result.job_id !== jobId ||
    result.status !== "SUCCEEDED" ||
    JSON.stringify(names) !== JSON.stringify([...EXPECTED_FILES].sort())
  ) {
    throw new Error("Danh sách kết quả không hợp lệ.");
  }

  const verified = {};
  const blobs = {};

  for (const name of names) {
    const record = result.files[name];

    if (
      !Number.isSafeInteger(record.size_bytes) ||
      record.size_bytes < 1 ||
      record.size_bytes > 50 * 1024 * 1024 ||
      !/^[0-9a-f]{64}$/.test(record.sha256)
    ) {
      throw new Error(`Metadata không hợp lệ: ${name}`);
    }

    const response = await fetchTimed(
      validateObjectURL(record.url), {}, 60000
    );

    if (!response.ok) {
      throw new Error(
        `Tải ${name}: HTTP ${response.status}. Bấm Xem để lấy link mới.`
      );
    }

    const bytes = await response.arrayBuffer();
    const digest = await sha256(bytes);

    if (bytes.byteLength !== record.size_bytes || digest !== record.sha256) {
      throw new Error(`Checksum/kích thước không khớp: ${name}`);
    }

    blobs[name] = new Blob([bytes], {type: record.content_type});
    verified[name] = {
      sha256: digest,
      size_bytes: bytes.byteLength,
      version_id: record.version_id
    };

    status(`Job: ${jobId}\nVERIFIED ${Object.keys(verified).length}/7: ${name}`);
  }

  for (const [name, caption] of [
    ["input_resized.png", "Ảnh đầu vào"],
    ["overlay.png", "Overlay phân vùng"],
    ["entropy_preview.png", "Entropy dự đoán"]
  ]) {
    const figure = document.createElement("figure");
    const image = document.createElement("img");
    image.src = blobURL(blobs[name]);
    image.alt = caption;
    const text = document.createElement("figcaption");
    text.textContent = caption;
    figure.append(image, text);
    $("images").append(figure);
  }

  for (const name of names) {
    const link = document.createElement("a");
    link.href = blobURL(blobs[name]);
    link.download = name;
    link.textContent = name;
    $("downloads").append(link);
  }

  const report = {
    job_id: jobId,
    status: "SUCCEEDED",
    model_version: result.model_version,
    verified_at: new Date().toISOString(),
    files: verified
  };

  const evidenceLink = document.createElement("a");
  evidenceLink.href = blobURL(new Blob(
    [JSON.stringify(report, null, 2)],
    {type: "application/json"}
  ));
  evidenceLink.download = `web-verification-${jobId}.json`;
  evidenceLink.textContent = "Tải evidence JSON";
  $("downloads").append(evidenceLink);

  status(`Job: ${jobId}\nSUCCEEDED — đã xác minh SHA-256 và kích thước 7/7 file.`);
}

async function run(action) {
  if (busy) return;
  busy = true;
  stopRequested = false;
  controls();
  try {
    await action();
  } catch (error) {
    status(error instanceof Error ? error.message : "Thao tác thất bại.");
  } finally {
    busy = false;
    controls();
  }
}

async function main() {
  const response = await fetch("/config.json", {cache: "no-store"});
  if (!response.ok) throw new Error("Không đọc được config.json.");
  config = await response.json();

  if (location.origin !== config.frontend_origin) {
    throw new Error("Mở đúng http://localhost:5173.");
  }

  $("job").value = localStorage.getItem(LAST_JOB) || "";

  $("login").onclick = () => run(login);
  $("logout").onclick = () => {
    logout().catch(() => status("Không hoàn tất đăng xuất. Đóng tab này."));
  };
  $("upload").onclick = () => run(upload);
  $("resume").onclick = () => run(async () => {
    clearResults();
    await monitor($("job").value.trim());
  });
  $("stop").onclick = () => {
    stopRequested = true;
    status("Sẽ dừng theo dõi sau request hiện tại; job AWS vẫn tiếp tục.");
  };

  controls();

  if (location.pathname === "/auth/callback") {
    try {
      await finishLogin();
    } catch (error) {
      tokens = null;
      controls();
      throw error;
    }
  }
}

main().catch(error => status(
  error instanceof Error ? error.message : "Không khởi tạo được ứng dụng."
));
