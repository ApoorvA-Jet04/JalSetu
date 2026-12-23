import { NavLink, Outlet } from "react-router-dom";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", shortLabel: "Home", end: true },
  { to: "/history", label: "History", shortLabel: "History", end: false },
  { to: "/water-passport", label: "WaterPassport", shortLabel: "Passport", end: false },
  { to: "/alerts", label: "Alerts", shortLabel: "Alerts", end: false },
  { to: "/complaints", label: "Complaints", shortLabel: "Reports", end: false },
  { to: "/demo", label: "Demo Mode", shortLabel: "Demo", end: false },
  { to: "/settings", label: "Settings", shortLabel: "Settings", end: false },
] as const;

export function Layout() {
  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">JalSetu 2.0</div>
        <span className="header-sub">Local Water Monitoring</span>
      </header>

      <div className="app-body">
        <aside className="sidebar" aria-label="Main navigation">
          <nav className="sidebar-nav">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  isActive ? "nav-link active" : "nav-link"
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </aside>

        <main className="main-content">
          <Outlet />
        </main>
      </div>

      <nav className="bottom-nav" aria-label="Mobile navigation">
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              isActive ? "bottom-link active" : "bottom-link"
            }
          >
            {item.shortLabel}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
