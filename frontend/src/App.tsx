import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { Shell } from './components/Shell'
import { EmptyState } from './components/ui'
import { Home } from './pages/Home'
import { Login } from './pages/Login'

export default function App() {
  // role comes from auth in Sprint 2; unauthenticated for now
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Shell role={null} />}>
          <Route path="/" element={<Home />} />
          <Route path="/login" element={<Login />} />
          <Route path="*" element={<EmptyState title="Page not found" />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
