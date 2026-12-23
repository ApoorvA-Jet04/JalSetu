import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Alerts } from "./pages/Alerts";
import { Complaints } from "./pages/Complaints";
import { Dashboard } from "./pages/Dashboard";
import { DemoAnalytics } from "./pages/DemoAnalytics";
import { History } from "./pages/History";
import { Settings } from "./pages/Settings";
import { WaterPassport } from "./pages/WaterPassport";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/history" element={<History />} />
          <Route path="/water-passport" element={<WaterPassport />} />
          <Route path="/alerts" element={<Alerts />} />
          <Route path="/complaints" element={<Complaints />} />
          <Route path="/demo" element={<DemoAnalytics />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
