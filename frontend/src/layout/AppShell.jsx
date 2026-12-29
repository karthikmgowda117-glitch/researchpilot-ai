import { useState, useCallback } from "react";
import { useLocation } from "react-router-dom";
import { Sidebar } from "./Sidebar";

export const AppShell = ({ children }) => {
  const [openPath, setOpenPath] = useState(null);
  const { pathname } = useLocation();
  const mobileOpen = openPath === pathname;

  const handleToggle = useCallback(() => {
    setOpenPath((prev) => (prev === pathname ? null : pathname));
  }, [pathname]);

  const handleClose = useCallback(() => {
    setOpenPath(null);
  }, []);

  return (
    <div className="rp-shell">
      <Sidebar mobileOpen={mobileOpen} onToggle={handleToggle} onClose={handleClose} />
      <main className="rp-main">
        <div className="rp-main-inner">{children}</div>
      </main>
    </div>
  );
};

export default AppShell;
