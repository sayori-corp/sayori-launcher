import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowRight, Box, Check, ChevronDown, ChevronRight, Download, FolderOpen, House, Images, Layers3, LoaderCircle,
  MemoryStick, Minus, Play, Plus, Puzzle, Settings2, Settings, Square, SquareTerminal, X,
} from 'lucide-react'
import { buildsShelf } from './lib/buildsShelf'
import { playButtonState } from './lib/launchView'
import { desktop, errorText, loaderName, pageNames, preview, themes, type Page, type Profile, type State, type Status, type Api } from './api'
import { BuildEditor, Modal, Preferences } from './dialogs'
import { AccountEditor, AccountIcon, providers } from './accounts'
import { Landscape } from './Landscape'
import { BuildSelect, Gallery, Log, Mods } from './screens'
import { version } from '../package.json'
import flower from '../assets/flower.png'
import '@fontsource-variable/manrope'
import './style.css'

const pageIcons = { Главная: House, Сборки: Layers3, Моды: Puzzle, Галерея: Images, Журнал: SquareTerminal }
const pages = pageNames.map(title => ({ title, icon: pageIcons[title] }))
type Popup = 'account' | 'preferences' | 'stop' | 'new' | 'update' | Profile

function App() {
  const [state, setState] = useState<State>(preview)
  const [status, setStatus] = useState<Status>({ phase: 'idle' })
  const [page, setPage] = useState<Page>('Главная')
  const [popup, setPopup] = useState<Popup>()
  const [message, setMessage] = useState('')
  const [installing, setInstalling] = useState(false)
  const [waiting, setWaiting] = useState(false)
  const [ready, setReady] = useState(false)
  const [available, setAvailable] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)
  const [checkMessage, setCheckMessage] = useState('')
  const [updateError, setUpdateError] = useState('')
  const checkingNow = useRef(false)
  const announced = useRef('')
  const timer = useRef<number | undefined>(undefined)
  const current = state.profiles.find(p => p.id === state.selected)
  const account = state.accounts.find(a => a.id === state.activeAccount)
  const active = status.phase === 'running' || status.phase === 'preparing'
  const locked = active || installing || waiting || !ready
  const home = page === 'Главная'
  const shelf = buildsShelf(state.profiles, current?.name ?? '', false, 3)
  const shown = home ? shelf.shown.slice(0, 3) : state.profiles
  if (home && current && !shown.includes(current)) shown[shown.length - 1] = current
  const play = playButtonState({
    modeKind: 'build', selected: state.selected, running: status.phase === 'running' ? [state.selected] : [],
    prelaunch: { open: status.phase === 'preparing', stage: 0, mode: 'launch',
      pct: status.pct ?? 0, label: status.label, msg: status.msg },
  })

  function notify(text: string) {
    clearTimeout(timer.current)
    setMessage(text)
    timer.current = window.setTimeout(() => setMessage(''), 5100)
  }
  async function action(run: () => Promise<unknown>) {
    try { await run() } catch (e) { notify(errorText(e)) }
  }
  async function checkUpdates(manual = false) {
    if (checkingNow.current) return
    checkingNow.current = true
    setChecking(true)
    setCheckMessage('')
    try {
      const next = await desktop().check_update()
      setAvailable(next)
      if (next && next !== announced.current) {
        announced.current = next
        if (!manual) notify(`Вышла новая версия Sayori ${next}`)
      }
      if (!next) setCheckMessage('Установлена последняя версия.')
    } catch (error) {
      if (manual) setCheckMessage(errorText(error))
    } finally {
      checkingNow.current = false
      setChecking(false)
    }
  }
  useEffect(() => {
    if (!ready || !window.pywebview) return
    void checkUpdates()
    const interval = window.setInterval(() => {
      if (!document.hidden && !document.querySelector('dialog[open]')) void checkUpdates()
    }, 4 * 60 * 60 * 1000)
    return () => clearInterval(interval)
  }, [ready])
  async function installUpdate() {
    if (locked || !available) return
    setWaiting(true)
    setUpdateError('')
    try { await desktop().install_update(available) }
    catch (error) {
      setUpdateError(errorText(error))
      setWaiting(false)
    }
  }
  useEffect(() => {
    const boot = () => action(async () => {
      const initial = await desktop().state()
      setState(initial)
      setPage(initial.settings.startPage)
      setStatus(await desktop().status())
      setReady(true)
    })
    if (window.pywebview?.api) void boot()
    else if (location.protocol !== 'about:') setReady(true)
    window.addEventListener('pywebviewready', boot)
    return () => window.removeEventListener('pywebviewready', boot)
  }, [])
  useEffect(() => {
    document.documentElement.classList.toggle('reduce-motion', state.settings.reduceMotion)
  }, [state.settings.reduceMotion])
  useEffect(() => {
    if (!active) return
    let live = true
    let id: number
    async function update() {
      try {
        const next = await desktop().status()
        if (live && status.phase === 'preparing' && next.phase === 'running' && state.activeAccount !== 'local') {
          const refreshed = await desktop().state()
          if (live) setState(prev => ({ ...prev, accounts: refreshed.accounts }))
        }
        if (live) setStatus(next)
      } catch (e) { notify(errorText(e)) }
      if (live) id = window.setTimeout(update, status.phase === 'running' ? 1000 : 240)
    }
    id = window.setTimeout(update, 160)
    return () => { live = false; clearTimeout(id) }
  }, [active, status.phase, state.activeAccount])

  const close = () => setPopup(undefined)
  function apply(next: State) {
    setState(next)
    close()
  }
  function select(id: string, goHome = false) {
    if (locked) return
    void action(async () => {
      setWaiting(true)
      try {
        setState(window.pywebview ? await desktop().select(id) : { ...state, selected: id })
        if (goHome) setPage('Главная')
      } finally { setWaiting(false) }
    })
  }
  const folder = (kind: Parameters<Api['open_folder']>[0]) => () => action(() => desktop().open_folder(kind, state.selected))
  const control = (kind: Parameters<Api['window_action']>[0]) => () => action(() => desktop().window_action(kind))
  const newBuild = () => setPopup('new')
  function playClick() {
    if (play.kind === 'stop') setPopup('stop')
    else if (play.kind === 'installing') void action(() => desktop().stop())
    else void action(async () => {
      setWaiting(true)
      try {
        setStatus(await desktop().launch())
        if (state.settings.openLog) setPage('Журнал')
      } finally { setWaiting(false) }
    })
  }
  return <>
    <aside>
      <div className="brand pywebview-drag-region"><img src={flower} alt="" draggable={false} />Sayori</div>
      <nav>
        {pages.map(({ title, icon: Icon }) => <button key={title} aria-current={page === title ? 'page' : undefined}
          onClick={() => setPage(title)} title={title}><Icon /> <span>{title}</span></button>)}
      </nav>
      <div className="side-bottom">
        {active && !home && <button className="running" onClick={() => setPage('Главная')}>
          <Play size={15} fill="currentColor" /><span>{play.kind === 'installing' ? `Загрузка ${play.pct}%` : 'В игре'}</span>
        </button>}
        <button onClick={folder('root')} title="Папка игры"><FolderOpen /><span>Папка игры</span></button>
        <button onClick={() => setPopup('preferences')} title="Настройки"><Settings /><span>Настройки</span></button>
        <div className="version">Sayori Launcher <span>v{version}</span></div>
      </div>
    </aside>
    <main>
      <div className="titlebar">
        <div className="pywebview-drag-region" onDoubleClick={control('maximize')} />
        <button title="Свернуть" onClick={control('minimize')}><Minus size={16} /></button>
        <button title="Развернуть или восстановить" onClick={control('maximize')}><Square size={12} /></button>
        <button title="Закрыть" onClick={control('close')}><X size={16} /></button>
      </div>
      <header className="row">
        <h1 className="pywebview-drag-region" onDoubleClick={control('maximize')}>{page}</h1>
        {available && <button className="secondary update-button" disabled={locked}
          title={locked ? 'Дождитесь завершения установки или закройте игру' : `Доступна версия ${available}`}
          onClick={() => { setUpdateError(''); setPopup('update') }}>
          <Download size={17} />Обновить до {available}
        </button>}
        <button className="profile" disabled={locked} onClick={() => setPopup('account')} title="Игровые профили">
          <AccountIcon provider={account?.provider ?? 'local'} id={account?.id} />
          <div><strong>{account?.name ?? state.settings.nick}</strong><small>{providers[account?.provider ?? 'local']}</small></div>
          <ChevronDown size={17} />
        </button>
      </header>
      <div className={`view ${home || !current ? 'home' : ''}`} key={page}>
        {!current ? ready && <section className="hero first-build">
          <Landscape theme={state.settings.defaultTheme} still={state.settings.reduceMotion} />
          <div className="hero-info">
            <div className="edition">Minecraft: Java Edition</div>
            <h2 className="long-name">Сборок пока нет</h2>
            <p className="metadata">Создайте первую сборку и выберите версию Minecraft.</p>
            <div className="inline hero-actions">
              <button className="primary" disabled={locked} onClick={newBuild}><Plus size={20} />Создать сборку</button>
            </div>
          </div>
        </section> : <>
        {home && <>
          <section className="hero">
            <Landscape key={current.theme} theme={current.theme} still={state.settings.reduceMotion || active} />
            <div className="hero-info">
              <div className="edition">Minecraft: Java Edition</div>
              <h2 title={current.name} className={current.name.length > 12 ? 'long-name' : ''}>{current.name}</h2>
              <div className="metadata"><Box size={17} />{current.version}<i />{loaderName(current)}
                <span /><MemoryStick size={19} />{current.ram} ГБ</div>
              <div className="inline hero-actions">
                <button className="primary play" disabled={installing || waiting || !ready} onClick={playClick}>
                  {play.kind === 'play' ? <><Play fill="currentColor" size={21} />Играть</> :
                    play.kind === 'stop' ? <><Square fill="currentColor" size={17} />Остановить</> : <><X />Отменить</>}
                </button>
                <button className="glass" disabled={locked} onClick={() => setPopup(current)} title="Настройки сборки"><Settings2 /></button>
                <button className="glass" onClick={folder('profile')} title="Папка сборки"><FolderOpen /></button>
              </div>
            </div>
            {play.kind === 'installing' && <div className="progress">
              <div className="row"><strong>{play.stage} {play.count}</strong><b>{play.pct}%</b></div>
              <progress max={100} value={play.pct} />
            </div>}
          </section>
          {status.phase === 'error' && <div className="launch-error">
            <span>{status.msg}</span><button onClick={() => setPage('Журнал')}>Журнал <ChevronRight size={16} /></button>
            <button aria-label="Скрыть ошибку" onClick={() => setStatus({ phase: 'idle' })}><X size={17} /></button>
          </div>}
        </>}
        {(home || page === 'Сборки') && <>
          <div className="row shelf-title">
            <h2>{home ? 'Мои сборки' : 'Все сборки'}<span>{state.profiles.length}</span></h2>
            <div className="inline">
              {home && state.profiles.length > 3 && <button className="link" onClick={() => setPage('Сборки')}>Показать все <ArrowRight size={16} /></button>}
              <button className="secondary add" disabled={locked} onClick={newBuild}><Plus size={18} />Новая сборка</button>
            </div>
          </div>
          <div className={`grid ${home ? 'shelf' : 'build-list'}`}>
            {shown.map(p => <article key={p.id} className={current.id === p.id ? 'chosen' : ''}>
              <button className="card" disabled={locked} onClick={() => select(p.id, !home)} aria-pressed={p.id === current.id}>
                {!home && <img className="cover pixel" src={themes[p.theme].art} alt="" />}
                <span className="card-info">
                  <img className="block pixel" src={themes[p.theme].block} alt="" />
                  <span><strong title={p.name}>{p.name}</strong><small>{p.version} · {loaderName(p)}</small></span>
                  {home && p.id === current.id && <i><Check size={13} strokeWidth={3.5} /></i>}
                </span>
              </button>
              {!home && <button className="icon edit" disabled={locked} title="Настройки сборки" onClick={() => setPopup(p)}><Settings2 /></button>}
            </article>)}
          </div>
        </>}
        {(page === 'Моды' || page === 'Журнал') && <BuildSelect profiles={state.profiles} current={current} select={select} locked={locked} />}
        {page === 'Моды' && <Mods current={current} open={folder(current.loader === 'optifine' ? 'shaderpacks' : 'mods')} add={newBuild}
          notify={notify} locked={locked} setInstalling={setInstalling} />}
        {page === 'Журнал' && <Log key={current.id} current={current} open={folder('logs')} notify={notify} running={active} />}
        {page === 'Галерея' && <Gallery current={current} open={folder('screenshots')} notify={notify} />}
        </>}
      </div>
    </main>
    {(popup === 'new' || typeof popup === 'object') &&
      <BuildEditor state={state} profile={popup === 'new' ? undefined : popup}
        forMods={page === 'Моды' ? current?.version ?? state.settings.defaultVersion : undefined} close={close} saved={next => {
        apply(next)
        if (popup === 'new' && page !== 'Моды') setPage('Главная')
      }} />}
    {popup === 'account' && <AccountEditor state={state} close={close} saved={apply} />}
    {popup === 'preferences' && <Preferences state={state} close={close} saved={apply} updates={
      <div className="update-check">
        <div className="row"><h3>Sayori {version}</h3>
          <button type="button" className="link" disabled={checking} onClick={() => void checkUpdates(true)}>
            {checking ? 'Проверяем…' : 'Проверить обновления'}
          </button>
        </div>
        <small aria-live="polite">{checkMessage || (available && `Доступна версия ${available}. Закройте настройки и нажмите «Обновить» вверху окна.`)}</small>
      </div>
    } />}
    {popup === 'update' && <Modal title={`Обновление Sayori ${available}`} close={() => { if (!waiting) close() }}>
      <p>Sayori скачает установщик с GitHub, проверит файл и перезапустится после установки. Ваши сборки и аккаунты сохранятся.</p>
      {updateError && <p className="error" role="alert">{updateError}</p>}
      <div className="actions">
        {!waiting && <button className="secondary" onClick={close}>Позже</button>}
        <button className="primary" disabled={locked} onClick={() => void installUpdate()}>
          {waiting ? <><LoaderCircle className="spinner" size={17} />Загрузка и проверка…</> : 'Обновить'}
        </button>
      </div>
    </Modal>}
    {popup === 'stop' && <Modal title="Остановить игру?" close={close}>
      <p>Принудительное закрытие может привести к потере несохранённого прогресса. Лучше выйти через меню игры.</p>
      <div className="actions"><button className="secondary" onClick={close}>Отмена</button>
        <button className="primary" onClick={() => { close(); void action(() => desktop().stop()) }}>Остановить</button></div>
    </Modal>}
    {message && <button role="status" className="toast" onClick={() => setMessage('')}>{message}<X size={16} /></button>}
  </>
}

createRoot(document.getElementById('root')!).render(<App />)
