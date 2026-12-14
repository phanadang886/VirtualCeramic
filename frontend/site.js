const homeView = document.querySelector("#home-view");
const accountView = document.querySelector("#account-view");
const homeTitle = document.querySelector("#home-title");
const accountTitle = document.querySelector("#auth-title");
let activePage;

function showPage(focusTitle = false) {
  const view = new URLSearchParams(location.search).get("view");
  const nextPage = view === "dang-nhap" || view === "dang-ky" ? view : "home";
  if (activePage === nextPage) return;

  activePage = nextPage;
  const accountIsOpen = nextPage !== "home";
  homeView.hidden = accountIsOpen;
  accountView.hidden = !accountIsOpen;

  if (accountIsOpen) {
    const isRegistration = nextPage === "dang-ky";
    document.querySelector(isRegistration ? "#mode-register" : "#mode-login").checked = true;
    document.title = isRegistration ? "Tạo tài khoản — vCraft" : "Đăng nhập — vCraft";
  } else {
    document.title = "Bát Tràng — Gốm & Nếp Sống";
  }

  if (focusTitle) {
    const title = accountIsOpen ? accountTitle : homeTitle;
    title.focus({ preventScroll: true });
  }
}

function navigatePage(view, { replace = false, focus = true } = {}) {
  const destination = new URL(location.href);
  if (view) destination.searchParams.set("view", view);
  else destination.searchParams.delete("view");
  destination.hash = "";
  if (replace) history.replaceState(null, "", destination);
  else history.pushState(null, "", destination);
  showPage(focus);
  window.scrollTo({ top: 0, behavior: "instant" });
}

for (const link of document.querySelectorAll("[data-page-link]")) {
  link.addEventListener("click", (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;

    event.preventDefault();
    navigatePage(new URL(link.href).searchParams.get("view"));
  });
}

window.addEventListener("popstate", () => showPage(true));
showPage();

const mobileNav = document.querySelector(".home-mobile-nav");
for (const link of mobileNav.querySelectorAll("nav a")) {
  link.addEventListener("click", () => {
    mobileNav.open = false;
  });
}

const products = [...document.querySelectorAll(".home-product")];
const searchToggle = document.querySelector("#toggle-search");
const searchForm = document.querySelector("#home-search");
const searchInput = document.querySelector("#product-query");
const searchResults = document.querySelector("#search-results");

searchToggle.addEventListener("click", () => {
  const opening = searchForm.hidden;
  searchForm.hidden = !opening;
  searchToggle.setAttribute("aria-expanded", String(opening));
  searchToggle.setAttribute("aria-label", opening ? "Đóng tìm kiếm" : "Mở tìm kiếm");
  if (opening) searchInput.focus();
});

function searchable(text) {
  return text.toLocaleLowerCase("vi").normalize("NFD").replace(/\p{Diacritic}/gu, "").replaceAll("đ", "d").trim();
}

function filterProducts(query) {
  const term = searchable(query);
  let matching = 0;
  for (const product of products) {
    const name = product.querySelector("h3").textContent;
    const description = product.querySelector("p").textContent;
    const matches = searchable(`${name} ${description}`).includes(term);
    product.hidden = !matches;
    if (matches) matching += 1;
  }

  searchResults.hidden = term === "";
  searchResults.textContent = matching
    ? `Tìm thấy ${matching} sản phẩm cho “${query}”.`
    : `Không tìm thấy sản phẩm cho “${query}”.`;
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  filterProducts(searchInput.value.trim());
  document.querySelector("#collection-title").focus({ preventScroll: true });
  document.querySelector("#bo-suu-tap").scrollIntoView();
});

document.querySelector("#show-all-products").addEventListener("click", () => {
  searchForm.reset();
  filterProducts("");
});

document.querySelector("#home-newsletter").addEventListener("submit", (event) => {
  event.preventDefault();
  document.querySelector("#newsletter-status").textContent = "Bản xem trước chưa kết nối danh sách nhận thư.";
});
