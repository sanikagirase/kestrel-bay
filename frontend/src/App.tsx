import { useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { LOCKED_EVENT, setPasscode } from './api/client'
import { PasscodeGate, Spinner, ThemeToggle, WakingUpNotice } from './components/ui'
import Dashboard from './pages/Dashboard'
import NotFound from './pages/NotFound'

// Charts are heavy; load them only when an item or Settings is opened.
const ItemDetail = lazy(() => import('./pages/ItemDetail'))
const Settings = lazy(() => import('./pages/Settings'))

function navClass({ isActive }: { isActive: boolean }): string {
  return `rounded-md px-3 py-1.5 text-sm font-medium ${isActive ? 'bg-surface-2 text-ink' : 'text-ink-2 hover:text-ink'}`
}

export default function App() {
  const [locked, setLocked] = useState(false)
  const queryClient = useQueryClient()

  useEffect(() => {
    const lock = () => setLocked(true)
    window.addEventListener(LOCKED_EVENT, lock)
    return () => window.removeEventListener(LOCKED_EVENT, lock)
  }, [])

  if (locked) {
    return (
      <PasscodeGate
        onSubmit={(passcode) => {
          setPasscode(passcode)
          setLocked(false)
          queryClient.invalidateQueries()
        }}
      />
    )
  }

  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-2">
        Skip to content
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-2.5">
          <NavLink to="/" className="flex items-center gap-2 font-semibold">
            <img src="/favicon.svg" alt="" className="h-6 w-6" />
            <span>Kestrel Bay</span>
            <span className="hidden text-sm font-normal text-ink-2 sm:inline">Inventory</span>
          </NavLink>
          <nav className="flex items-center gap-1" aria-label="Main">
            <NavLink to="/" end className={navClass}>
              Monday
            </NavLink>
            <NavLink to="/settings" className={navClass}>
              Settings
            </NavLink>
            <ThemeToggle />
          </nav>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-7xl px-4 py-5">
        <Suspense fallback={<Spinner />}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/item/:code" element={<ItemDetail />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </main>
      <WakingUpNotice />
    </div>
  )
}
