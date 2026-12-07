class ApiRequestError extends Error {
  constructor(status, body) {
    super(body?.message || "Máy chủ vCraft chưa phản hồi. Vui lòng thử lại.");
    this.status = status;
    this.code = body?.code;
    this.fields = body?.details?.fields ?? {};
    this.reason = body?.details?.reject_reason;
  }
}

async function api(path, body) {
  const options = { credentials: "same-origin", headers: { Accept: "application/json" } };
  if (body !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`/api${path}`, options);
  } catch {
    throw new ApiRequestError(0);
  }
  if (response.status === 204) return null;

  const json = response.headers.get("Content-Type")?.includes("application/json");
  const data = json ? await response.json() : null;
  if (!response.ok || !json) throw new ApiRequestError(response.status, data?.error);
  return data;
}

const fieldPrompts = {
  email: "Nhập địa chỉ email hợp lệ.",
  password: "Nhập mật khẩu đúng độ dài yêu cầu.",
  name: "Nhập họ tên từ 2 đến 100 ký tự.",
  workshop_name: "Nhập tên hộ hoặc xưởng.",
  recipient: "Nhập họ tên người nhận.",
  phone: "Nhập số điện thoại hợp lệ.",
  address: "Nhập địa chỉ giao hàng đầy đủ.",
  code: "Nhập đúng 6 chữ số.",
};

function clearFieldErrors(form) {
  for (const field of form.querySelectorAll("[aria-invalid='true']")) {
    field.removeAttribute("aria-invalid");
    const error = document.getElementById(`${field.id}-error`);
    const descriptions = (field.getAttribute("aria-describedby") ?? "").split(" ")
      .filter((id) => id && id !== error?.id);
    if (descriptions.length) field.setAttribute("aria-describedby", descriptions.join(" "));
    else field.removeAttribute("aria-describedby");
    error?.remove();
  }
}

function showFieldErrors(form, fields) {
  let first;
  for (const [name, message] of Object.entries(fields)) {
    const field = form.elements.namedItem(name);
    if (!field?.id || field.disabled) continue;
    const error = document.createElement("p");
    error.id = `${field.id}-error`;
    error.className = "field-error";
    error.textContent = message;
    field.setAttribute("aria-invalid", "true");
    field.setAttribute("aria-describedby", [field.getAttribute("aria-describedby"), error.id].filter(Boolean).join(" "));
    field.after(error);
    first ??= field;
  }
  first?.focus();
  return Boolean(first);
}

function validateInputs(form) {
  const fields = {};
  for (const input of form.querySelectorAll("input, select, textarea")) {
    if (input.willValidate && (!input.validity.valid || (input.required && !input.value.trim()))) {
      fields[input.name] = fieldPrompts[input.name] ?? "Kiểm tra lại giá trị đã nhập.";
    }
  }
  return !showFieldErrors(form, fields);
}

function submitButton(form) {
  return form.querySelector("button[type='submit']");
}

function setFormBusy(form, busy) {
  form.setAttribute("aria-busy", String(busy));
  submitButton(form).disabled = busy;
}

function showFormError(form, notice, error) {
  notice.textContent = showFieldErrors(form, error.fields ?? {}) ? "" : error.message;
}

const guestHeader = document.querySelector("#guest-account");
const accountHeader = document.querySelector("#signed-in-account");
const displayName = document.querySelector("#account-name");
const fullDisplayName = document.querySelector("#full-account-name");
const accountNotice = document.querySelector("#account-notice");
const logoutButton = document.querySelector("#logout");
const loginForm = document.querySelector("#login-form");
const registerForm = document.querySelector("#register-form");
const workshopInput = document.querySelector("#workshop-name");
let currentUser = null;

function setCurrentUser(user) {
  currentUser = user;
  guestHeader.hidden = Boolean(user);
  accountHeader.hidden = !user;
  accountHeader.open = false;
  displayName.textContent = user?.name ?? "";
  displayName.title = displayName.textContent;
  fullDisplayName.textContent = displayName.textContent;
  for (const link of document.querySelectorAll("[data-guest-only]")) link.hidden = Boolean(user);
}

function notifyHome(message) {
  accountNotice.hidden = !message;
  accountNotice.textContent = message;
}

function finishAccount(user, message) {
  setCurrentUser(user);
  notifyHome(message);
  navigatePage(null, { replace: true });
}

const sessionReady = api("/auth/me").then((user) => {
  if (!currentUser) setCurrentUser(user);
  if (activePage !== "home") navigatePage(null, { replace: true });
}).catch(() => null);

for (const mode of document.querySelectorAll("[name='auth-mode']")) {
  mode.addEventListener("change", () => {
    navigatePage(mode.id === "mode-register" ? "dang-ky" : "dang-nhap", { focus: false });
  });
}

function updateRegistrationRole() {
  const artisan = registerForm.elements.role.value === "artisan";
  workshopInput.disabled = !artisan;
  workshopInput.required = artisan;
}

registerForm.addEventListener("change", updateRegistrationRole);

function enableAccountForm(form, notice, action) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitButton(form).disabled) return;
    notice.textContent = "";
    clearFieldErrors(form);
    if (!validateInputs(form)) return;

    const values = new FormData(form);
    setFormBusy(form, true);
    try {
      await action(values);
      form.reset();
      updateRegistrationRole();
    } catch (error) {
      showFormError(form, notice, error);
      if (error.reason) notice.textContent += ` ${error.reason}`;
    } finally {
      setFormBusy(form, false);
    }
  });
}

enableAccountForm(loginForm, document.querySelector("#login-message"), async (values) => {
  await sessionReady;
  const result = await api("/auth/login", {
    email: values.get("email").trim(),
    password: values.get("password"),
    remember: values.has("remember"),
  });
  finishAccount(result.user, "Đã đăng nhập thành công.");
});

enableAccountForm(registerForm, document.querySelector("#register-message"), async (values) => {
  await sessionReady;
  const payload = Object.fromEntries(values);
  payload.name = payload.name.trim();
  payload.email = payload.email.trim();
  const account = await api("/auth/register", payload);
  if (account.status === "pending") {
    finishAccount(null, "Đã tạo tài khoản hộ gia đình. Ban quản lý sẽ duyệt tài khoản trước khi bạn đăng nhập.");
    return;
  }
  const user = await api("/auth/me");
  finishAccount(user, "Đã tạo tài khoản và đăng nhập thành công.");
});

logoutButton.addEventListener("click", async () => {
  logoutButton.disabled = true;
  try {
    await api("/auth/logout", {});
    setCurrentUser(null);
    document.dispatchEvent(new Event("vcraft-logout"));
    notifyHome("Đã đăng xuất.");
    guestHeader.focus();
  } catch (error) {
    notifyHome(error.message);
  } finally {
    logoutButton.disabled = false;
  }
});
