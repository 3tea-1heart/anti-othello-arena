import { HashRouter, Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { UiProvider } from './state'
import Home from './pages/Home'
import Play from './pages/Play'
import Studies from './pages/Studies'
import Watch from './pages/Watch'
import Ladder from './pages/Ladder'
import Bots from './pages/Bots'
import BotDetail from './pages/BotDetail'
import ReplayPage from './pages/Replay'
import Analytics from './pages/Analytics'
import Evolution from './pages/Evolution'
import Submit from './pages/Submit'
import Docs from './pages/Docs'

export default function App() {
  return (
    <UiProvider>
      <HashRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Home />} />
            <Route path="play" element={<Play />} />
            <Route path="studies/:number?" element={<Studies />} />
            <Route path="watch" element={<Watch />} />
            <Route path="ladder" element={<Ladder />} />
            <Route path="bots" element={<Bots />} />
            <Route path="bots/:id" element={<BotDetail />} />
            <Route path="replay" element={<ReplayPage />} />
            <Route path="replay/:id" element={<ReplayPage />} />
            <Route path="analytics" element={<Analytics />} />
            <Route path="evolution" element={<Evolution />} />
            <Route path="submit" element={<Submit />} />
            <Route path="docs" element={<Docs />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </HashRouter>
    </UiProvider>
  )
}
