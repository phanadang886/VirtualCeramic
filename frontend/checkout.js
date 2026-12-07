const currency = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND" });
const productDialog = document.querySelector("#product-dialog");
const productOptions = document.querySelector("#product-options");
const productImage = document.querySelector("#product-dialog-image");
const variantInput = document.querySelector("#product-variant");
const quantityInput = document.querySelector("#product-quantity");
const productPrice = document.querySelector("#product-dialog-price");
const productStatus = document.querySelector("#product-dialog-status");
const cartDialog = document.querySelector("#cart-dialog");
const cartItems = document.querySelector("#cart-items");
const cartCount = document.querySelector("#cart-count");
const cartTotal = document.querySelector("#cart-total");
const cartEmpty = document.querySelector("#cart-empty");
const cartMessage = document.querySelector("#cart-message");
const openCart = document.querySelector("#open-cart");
const startCheckout = document.querySelector("#start-checkout");
const cart = new Map();
let catalogRequest;
let selectedCard;
let selectedProduct;

function getCatalog() {
  catalogRequest ??= api("/store/catalog").then((items) => new Map(items.map((item) => [item.id, item])))
    .catch((error) => {
      catalogRequest = null;
      throw error;
    });
  return catalogRequest;
}

function currentVariant() {
  return selectedProduct?.variants.find((variant) => variant.id === variantInput.value);
}

function updateProductPrice() {
  const variant = currentVariant();
  productPrice.textContent = variant ? currency.format(variant.unit_price) : "";
}

async function showProduct(card, chooseOptions) {
  selectedCard = card;
  selectedProduct = null;
  const photo = card.querySelector("img");
  productImage.sizes = "(max-width: 520px) 80vw, 420px";
  productImage.srcset = photo.srcset;
  productImage.src = photo.src;
  productImage.alt = photo.alt;
  document.querySelector("#product-dialog-title").textContent = card.querySelector("h3").textContent;
  document.querySelector("#product-dialog-description").textContent = card.querySelector("p").textContent;
  variantInput.replaceChildren();
  quantityInput.value = "1";
  quantityInput.setCustomValidity("");
  productPrice.textContent = "";
  productStatus.textContent = "Đang tải phân loại sản phẩm…";
  setFormBusy(productOptions, true);
  productDialog.showModal();
  try {
    const catalog = await getCatalog();
    if (selectedCard !== card || !productDialog.open) return;
    selectedProduct = catalog.get(card.dataset.productId);
    if (!selectedProduct) {
      productStatus.textContent = "Sản phẩm này chưa có sẵn để đặt.";
      return;
    }
    for (const variant of selectedProduct.variants) {
      variantInput.add(new Option(`${variant.label} · ${currency.format(variant.unit_price)}`, variant.id));
    }
    productStatus.textContent = "";
    updateProductPrice();
    setFormBusy(productOptions, false);
    if (chooseOptions) variantInput.focus();
  } catch (error) {
    if (selectedCard === card && productDialog.open) productStatus.textContent = error.message;
  }
}

for (const product of products) {
  product.querySelector("[data-cart-add]").addEventListener("click", () => showProduct(product, true));
  product.querySelector("[data-product-details]").addEventListener("click", () => showProduct(product, false));
}

variantInput.addEventListener("change", () => {
  quantityInput.setCustomValidity("");
  updateProductPrice();
});
quantityInput.addEventListener("input", () => quantityInput.setCustomValidity(""));

function cartRow(key, line) {
  const row = document.createElement("li");
  const summary = document.createElement("span");
  summary.textContent = `${line.product.name} · ${line.variant.label} · ${currency.format(line.variant.unit_price)}`;

  const changeQuantity = document.createElement("input");
  changeQuantity.type = "number";
  changeQuantity.min = "1";
  changeQuantity.max = "20";
  changeQuantity.value = line.quantity;
  changeQuantity.required = true;
  changeQuantity.setAttribute("aria-label", `Số lượng ${line.product.name}, ${line.variant.label}`);
  const lineTotal = document.createElement("span");
  lineTotal.className = "cart-line-total";
  lineTotal.textContent = currency.format(line.variant.unit_price * line.quantity);
  changeQuantity.addEventListener("change", () => {
    if (!changeQuantity.reportValidity()) {
      changeQuantity.value = line.quantity;
      return;
    }
    line.quantity = changeQuantity.valueAsNumber;
    lineTotal.textContent = currency.format(line.variant.unit_price * line.quantity);
    updateCartTotals();
  });

  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "home-button home-button-outline";
  remove.textContent = "Bỏ";
  remove.setAttribute("aria-label", `Bỏ ${line.product.name}, ${line.variant.label} khỏi giỏ`);
  remove.addEventListener("click", () => {
    cart.delete(key);
    row.remove();
    updateCartTotals();
    (cartItems.querySelector("input") ?? document.querySelector("#close-cart")).focus();
  });

  const controls = document.createElement("div");
  controls.className = "cart-line-controls";
  controls.append(changeQuantity, lineTotal, remove);
  row.append(summary, controls);
  return row;
}

function updateCartTotals() {
  let quantity = 0;
  let total = 0;
  for (const line of cart.values()) {
    quantity += line.quantity;
    total += line.variant.unit_price * line.quantity;
  }
  cartCount.textContent = quantity;
  openCart.setAttribute("aria-label", `Mở giỏ hàng, ${quantity} sản phẩm`);
  cartEmpty.hidden = quantity > 0;
  cartItems.hidden = quantity === 0;
  cartTotal.hidden = quantity === 0;
  startCheckout.hidden = quantity === 0;
  cartTotal.textContent = `Tạm tính ${currency.format(total)}`;
}

function renderCart() {
  cartItems.replaceChildren(...Array.from(cart, ([key, line]) => cartRow(key, line)));
  updateCartTotals();
}

productOptions.addEventListener("submit", (event) => {
  event.preventDefault();
  const variant = currentVariant();
  if (!variant) return;
  const key = `${selectedProduct.id}:${variant.id}`;
  const quantity = (cart.get(key)?.quantity ?? 0) + quantityInput.valueAsNumber;
  if (quantity > 20) {
    quantityInput.setCustomValidity("Mỗi phân loại có thể đặt tối đa 20 sản phẩm.");
    quantityInput.reportValidity();
    return;
  }
  cart.set(key, { product: selectedProduct, variant, quantity });
  renderCart();
  productStatus.textContent = `Đã thêm ${selectedProduct.name}. Trong giỏ có ${quantity} món thuộc phân loại này.`;
});

openCart.addEventListener("click", async () => {
  await sessionReady;
  cartMessage.textContent = "";
  startCheckout.textContent = currentUser ? "Tiến hành đặt hàng" : "Đăng nhập để đặt hàng";
  renderCart();
  cartDialog.showModal();
});

document.addEventListener("vcraft-logout", () => {
  cart.clear();
  renderCart();
  clearCheckout();
});

const checkoutDialog = document.querySelector("#checkout-dialog");
const checkoutTitle = document.querySelector("#checkout-title");
const checkoutDetails = document.querySelector("#checkout-details");
const checkoutVerification = document.querySelector("#checkout-verification");
const checkoutMessage = document.querySelector("#checkout-message");
const checkoutSteps = [...checkoutDialog.querySelectorAll(".checkout-step")];
const placeOrder = document.querySelector("#place-order");
const shippingLabels = { standard: "Giao tiêu chuẩn", express: "Giao nhanh" };
const paymentLabels = {
  cod: "Thanh toán khi nhận hàng",
  bank_qr: "Chuyển khoản qua QR",
  card: "Thẻ tín dụng hoặc ghi nợ",
  wallet: "Ví điện tử",
};
let checkoutRequest;
let pendingOrder;
let checkoutBusy = false;

function textAt(selector, value) {
  document.querySelector(selector).textContent = value;
}

function checkoutStep(id, title) {
  for (const step of checkoutSteps) step.hidden = step.id !== id;
  checkoutTitle.textContent = title;
  checkoutMessage.textContent = "";
  checkoutDialog.scrollTop = 0;
  checkoutTitle.focus({ preventScroll: true });
}

function clearCheckout() {
  checkoutDetails.reset();
  checkoutVerification.reset();
  clearFieldErrors(checkoutDetails);
  clearFieldErrors(checkoutVerification);
  checkoutRequest = undefined;
  pendingOrder = undefined;
  textAt("#demo-code", "");
  const qr = document.querySelector("#verification-qr");
  qr.removeAttribute("src");
  qr.hidden = true;
}

function signInForOrder(message) {
  if (checkoutDialog.open) checkoutDialog.close();
  if (cartDialog.open) cartDialog.close();
  notifyHome(message);
  navigatePage("dang-nhap");
  document.querySelector("#login-message").textContent = message;
}

startCheckout.addEventListener("click", () => {
  if (!currentUser) {
    signInForOrder("Đăng nhập tài khoản khách hàng để tiếp tục đặt hàng.");
    return;
  }
  if (currentUser.role !== "buyer") {
    cartMessage.textContent = "Dùng tài khoản khách hàng để đặt mua sản phẩm.";
    return;
  }

  clearCheckout();
  checkoutDetails.elements.recipient.value = currentUser.name;
  cartDialog.close();
  checkoutDialog.showModal();
  checkoutStep("checkout-details", "Thông tin đặt hàng");
});

function newRequestId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

function renderReview(quote) {
  textAt("#review-delivery", `${quote.recipient} · ${quote.phone} · ${quote.address} · ${shippingLabels[quote.shipping_method]}`);
  textAt("#review-payment", paymentLabels[quote.payment_method]);
  const lines = quote.items.map((item) => {
    const line = document.createElement("li");
    const name = document.createElement("span");
    name.textContent = `${item.name} · ${item.variant} × ${item.quantity}`;
    const price = document.createElement("span");
    price.textContent = currency.format(item.total);
    line.append(name, price);
    return line;
  });
  document.querySelector("#review-items").replaceChildren(...lines);
  textAt("#review-subtotal", currency.format(quote.subtotal));
  textAt("#review-shipping", currency.format(quote.shipping_fee));
  textAt("#review-discount-label", quote.discount_code ? `Giảm giá · ${quote.discount_code}` : "Giảm giá");
  textAt("#review-discount", currency.format(-quote.discount));
  textAt("#review-total", currency.format(quote.total));
  checkoutStep("checkout-review", "Kiểm tra đơn hàng");
}

function showCheckoutError(error, form) {
  if (error.status === 401) {
    setCurrentUser(null);
    signInForOrder("Phiên đăng nhập đã hết hạn. Đăng nhập lại để tiếp tục.");
    return;
  }
  if (form) showFormError(form, checkoutMessage, error);
  else checkoutMessage.textContent = error.message;
}

function setCheckoutBusy(busy) {
  checkoutBusy = busy;
  checkoutDialog.setAttribute("aria-busy", String(busy));
  for (const button of checkoutDialog.querySelectorAll("button")) {
    button.disabled = busy;
  }
}

checkoutDialog.addEventListener("cancel", (event) => {
  if (checkoutBusy) event.preventDefault();
});

checkoutDialog.addEventListener("close", () => {
  clearCheckout();
  textAt("#review-delivery", "");
  textAt("#completed-order-delivery", "");
});

checkoutDetails.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (checkoutBusy) return;
  clearFieldErrors(checkoutDetails);
  checkoutMessage.textContent = "";
  if (!validateInputs(checkoutDetails)) return;

  const payload = {
    ...Object.fromEntries(new FormData(checkoutDetails)),
    items: Array.from(cart.values(), (line) => ({
      product_id: line.product.id, variant_id: line.variant.id, quantity: line.quantity,
    })),
  };
  setCheckoutBusy(true);
  try {
    const quote = await api("/store/checkout/quote", payload);
    checkoutRequest = { ...payload, request_id: newRequestId(), expected_total: quote.total };
    renderReview(quote);
  } catch (error) {
    showCheckoutError(error, checkoutDetails);
  } finally {
    setCheckoutBusy(false);
  }
});

function completeCheckout(order) {
  cart.clear();
  renderCart();
  const { quote } = order;
  textAt("#completed-order-code", order.order_code);
  textAt(
    "#completed-order-status",
    `${currency.format(quote.total)} · ${order.payment_status === "awaiting_cod" ? "Thanh toán khi nhận hàng" : "Đã xác thực thanh toán demo"}`,
  );
  textAt("#completed-order-delivery", `${shippingLabels[quote.shipping_method]} · ${quote.recipient} · ${quote.address}`);
  checkoutStep("checkout-success", "Đã xác nhận đơn hàng");
  notifyHome(`Đã xác nhận đơn hàng ${order.order_code}.`);
  clearCheckout();
}

function showVerification(order) {
  pendingOrder = order;
  checkoutVerification.reset();
  clearFieldErrors(checkoutVerification);
  const qr = document.querySelector("#verification-qr");
  qr.hidden = !order.qr_image;
  if (order.qr_image) qr.src = order.qr_image;
  else qr.removeAttribute("src");
  textAt("#demo-code", order.demo_code);
  textAt(
    "#verification-instructions",
    order.qr_image
      ? "Quét QR để lấy mã, hoặc dùng mã demo hiển thị bên dưới. Mã có hiệu lực trong 5 phút."
      : `Nhập mã OTP demo cho ${paymentLabels[order.quote.payment_method]}. Mã có hiệu lực trong 5 phút.`,
  );
  checkoutStep("checkout-verification", "Xác thực thanh toán demo");
}

placeOrder.addEventListener("click", async () => {
  if (checkoutBusy || !checkoutRequest) return;
  checkoutMessage.textContent = "";
  setCheckoutBusy(true);
  try {
    const order = await api("/store/checkouts", checkoutRequest);
    if (order.status === "confirmed") completeCheckout(order);
    else showVerification(order);
  } catch (error) {
    showCheckoutError(error);
  } finally {
    setCheckoutBusy(false);
  }
});

function editCheckout() {
  checkoutStep("checkout-details", "Thông tin đặt hàng");
}

document.querySelector("#edit-order").addEventListener("click", editCheckout);
document.querySelector("#restart-order").addEventListener("click", editCheckout);

checkoutVerification.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (checkoutBusy || !pendingOrder) return;
  clearFieldErrors(checkoutVerification);
  checkoutMessage.textContent = "";
  if (!validateInputs(checkoutVerification)) return;

  const code = checkoutVerification.elements.code.value;
  setCheckoutBusy(true);
  try {
    const order = await api(`/store/checkouts/${pendingOrder.id}/confirm`, { code });
    completeCheckout(order);
  } catch (error) {
    showCheckoutError(error, checkoutVerification);
  } finally {
    setCheckoutBusy(false);
  }
});
