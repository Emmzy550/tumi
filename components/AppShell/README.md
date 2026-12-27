# AppShell

The app frame: left sidebar with the Tumi wordmark and nav, compact top bar with company name, environment badge, search and user menu.

- `t-shell` › `nav.t-sidebar` (`t-wordmark`, `a.t-nav` with `aria-current="page"` on the active item, `t-nav__count` for the handover queue) + content with `header.t-topbar` and `main`.
- Below 900px the sidebar becomes a drawer opened from a menu button in the top bar, with `shadow-overlay`, a focus trap and Escape to close.
- Page title in `title` at the top of `main`.
