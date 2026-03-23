import { createBrowserRouter } from 'react-router-dom';

import HomePage from './pages/HomePage';
import DashboardMainPage from './pages/DashboardMainPage';
import DashboardHistoryPage from './pages/DashboardHistoryPage';

const router = createBrowserRouter([
  {
    path: '/',
    element: <HomePage />,
  },
  {
    path: '/dashboard/main',
    element: <DashboardMainPage />,
  },
  {
    path: '/dashboard/history',
    element: <DashboardHistoryPage />,
  },
]);

export default router;
