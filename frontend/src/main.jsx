import { StrictMode, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import 'bootstrap/dist/css/bootstrap.min.css'
import './index.css'
import App from './App.jsx'

// The Admin Console lives on its own path and is never linked from the chat UI.
const AdminConsole = lazy(() => import('./AdminConsole.jsx'))
const isAdminRoute = /^\/admin\/?$/.test(window.location.pathname)

createRoot(document.getElementById('root')).render(
  <StrictMode>
    {isAdminRoute ? (
      <Suspense fallback={null}>
        <AdminConsole />
      </Suspense>
    ) : (
      <App />
    )}
  </StrictMode>,
)
