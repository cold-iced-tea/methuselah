// Runs before the first paint, so the page never flashes the wrong colours.
// The choice is kept in a cookie because a cookie, unlike other page storage, survives a change of port.
window.look = {
  get() { return (document.cookie.match(/(?:^|; )look=(light|dark)(?:;|$)/) || [])[1] || "system"; },
  set(to) {
    document.cookie = to === "light" || to === "dark" ? `look=${to}; Path=/; Max-Age=31536000; SameSite=Strict` : "look=; Path=/; Max-Age=0; SameSite=Strict";
    this.wear();
  },
  wear() {
    const to = this.get(), root = document.documentElement;
    if (to === "system") delete root.dataset.theme; else root.dataset.theme = to;
    document.querySelector('meta[name="color-scheme"]').content = to === "system" ? "light dark" : to;
  },
};
window.look.wear();
addEventListener("pageshow", () => window.look.wear()); // another window may have changed it meanwhile
addEventListener("focus", () => window.look.wear());
