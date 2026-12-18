import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Check, ChevronDown, Download, FolderOpen, Image as ImageIcon, LoaderCircle, Puzzle,
  RefreshCw, Search, Terminal, type LucideIcon,
} from 'lucide-react'
import { consoleParts, logLevelClass } from './lib/ansi'
import { filterShots } from './lib/shotFilter'
import { desktop, errorText, loaderName, type Hit, type Mod, type Profile, type Shot } from './api'
import { Modal } from './dialogs'

export function Empty({ icon: Icon, children }: { icon: LucideIcon; children: ReactNode }) {
  return <div className="empty"><Icon size={34} />{children}</div>
}

export function BuildSelect({ profiles, current, select, locked }: {
  profiles: Profile[]; current: Profile; select: (id: string) => void; locked: boolean
}) {
  const label = (p: Profile) => `${p.name} · ${p.version} · ${loaderName(p)}`
  return <span className="select"><select aria-label="Сборка" disabled={locked} value={current.id} onChange={e => select(e.target.value)}>
    <button type="button">{label(current)}</button>
    {profiles.map(p => <option value={p.id} key={p.id}>{label(p)}</option>)}
  </select><ChevronDown /></span>
}

function SearchBox({ value, set, placeholder }: { value: string; set: (v: string) => void; placeholder: string }) {
  return <label className="search"><Search size={17} /><input type="search" value={value}
    onChange={e => set(e.target.value)} placeholder={placeholder} aria-label={placeholder} /></label>
}

type Panel = { current: Profile; open: () => void; notify: (message: string) => void }

export function Mods({ current, open, notify, add, locked, setInstalling }: Panel & {
  add: () => void; locked: boolean; setInstalling: (v: boolean) => void
}) {
  const [files, setFiles] = useState<Mod[]>([])
  const [query, setQuery] = useState('')
  const [catalog, setCatalog] = useState(false)
  const [list, setList] = useState<Hit[]>([])
  const [loading, setLoading] = useState(false)
  const [installing, setLocal] = useState('')
  const [error, setError] = useState('')
  const pid = current.id
  const refresh = () => desktop().mod_list(pid).then(setFiles).catch(e => notify(errorText(e)))
  useEffect(() => {
    if (window.pywebview && (current.loader === 'fabric' || current.loader === 'quilt')) void refresh()
  }, [pid])
  useEffect(() => {
    if (!catalog) return
    let active = true
    setLoading(true)
    setError('')
    const timer = window.setTimeout(async () => {
      try {
        const hits = await desktop().mod_search(pid, query.trim())
        if (active) setList(hits)
      } catch (e) {
        if (active) setError(errorText(e))
      } finally {
        if (active) setLoading(false)
      }
    }, 350)
    return () => { active = false; clearTimeout(timer) }
  }, [catalog, pid, query])
  async function install(hit: Hit) {
    setLocal(hit.id)
    setInstalling(true)
    try {
      const jars = await desktop().mod_install(pid, hit.id)
      notify(`${hit.name} · установлено файлов: ${jars.length}`)
    } catch (e) { notify(errorText(e)) }
    finally {
      await refresh()
      setInstalling(false)
      setLocal('')
    }
  }
  if (current.loader === 'optifine') return <Empty icon={ImageIcon}><h2>Шейдеры OptiFine</h2>
    <p>Положите ZIP-файл в папку шейдеров и выберите его в настройках графики Minecraft.<br />
      Для модов с Modrinth выберите сборку Fabric или Quilt.</p>
    <button className="secondary" onClick={open}><FolderOpen size={17} />Папка шейдеров</button>
  </Empty>
  if (current.loader === 'vanilla') return <Empty icon={Puzzle}><h2>В этой сборке нет загрузчика модов</h2>
    <p>Выберите сборку Fabric или Quilt в списке выше или создайте новую.</p>
    <button className="primary" disabled={locked} onClick={add}>Создать сборку</button>
  </Empty>
  return <>
    <div className="toolbar row">
      <div className="segmented">
        <button aria-pressed={!catalog} onClick={() => setCatalog(false)}>Установлено · {files.length}</button>
        <button aria-pressed={catalog} onClick={() => setCatalog(true)}>Modrinth</button>
      </div>
      {catalog ? <SearchBox placeholder="Найти мод" value={query} set={setQuery} /> :
        <div className="inline">
          <button className="icon" title="Обновить список" onClick={refresh}><RefreshCw /></button>
          <button className="secondary" onClick={open}><FolderOpen size={17} />Папка модов</button>
        </div>}
    </div>
    {!catalog && (files.length === 0 ?
      <Empty icon={Puzzle}><h2>Моды ещё не установлены</h2>
        <p>Найдите моды для {loaderName(current)} {current.version} или положите свои JAR в папку модов.</p>
        <button className="primary" onClick={() => setCatalog(true)}>Найти на Modrinth</button></Empty> :
      files.map(mod =>
        <label className="list-item" key={mod.file}>
          <Puzzle /><div><h3 title={mod.file}>{mod.file.replace(/\.disabled$/, '')}</h3>
          <small>{(mod.bytes / 1048576).toFixed(2)} МБ · {mod.enabled ? 'Включён' : 'Выключен'}</small></div>
          <input className="switch" type="checkbox" disabled={locked} checked={mod.enabled} onChange={async () => {
            try { setFiles(await desktop().mod_toggle(pid, mod.file)) } catch (e) { notify(errorText(e)) }
          }} />
        </label>))}
    {catalog && (loading ? <Empty icon={LoaderCircle}>Загрузка…</Empty> :
      error || !list.length ? <Empty icon={Search}>{error || 'Нет подходящих модов'}</Empty> :
        list.map(hit => {
          const present = files.some(m => m.id === hit.id)
          return <div className="list-item" key={hit.id}>
            {hit.icon?.startsWith('https://cdn.modrinth.com/') ? <img src={hit.icon} alt="" /> : <Puzzle />}
            <div><h3>{hit.name} <small> · {hit.author}</small></h3><p title={hit.description}>{hit.description}</p></div>
            <button className="secondary" disabled={locked || present} onClick={() => install(hit)}>
              {present ? <><Check size={16} />Установлен</> : installing === hit.id ? 'Установка…' :
                <><Download size={16} />Установить</>}
            </button>
          </div>
        }))}
  </>
}

function Picture({ shot, full = false }: { shot: Shot; full?: boolean }) {
  const [src, setSrc] = useState('')
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    desktop().picture(shot.pid, shot.name, full).then(setSrc).catch(() => setFailed(true))
  }, [shot, full])
  return failed ? <p>Снимок недоступен</p> : src ? <img src={src} alt={shot.name} /> : <LoaderCircle />
}

export function Gallery({ open, notify }: Panel) {
  const [shots, setShots] = useState<Shot[]>([])
  const [query, setQuery] = useState('')
  const [view, setView] = useState<Shot>()
  const [cap, setCap] = useState(18)
  const visible = filterShots(shots, query, '')
  function refresh() {
    desktop().screenshots().then(setShots).catch(e => notify(errorText(e)))
  }
  useEffect(() => { if (window.pywebview) refresh() }, [])
  return <>
    <div className="toolbar row">
      <SearchBox value={query} set={setQuery} placeholder="Имя снимка или сборки" />
      <div className="inline">
        <button className="icon" title="Обновить" onClick={refresh}><RefreshCw /></button>
        <button className="secondary" onClick={open}><FolderOpen size={17} />Папка снимков</button>
      </div>
    </div>
    {visible.length ? <div className="grid gallery">
      {visible.slice(0, cap).map(shot => <button key={shot.pid + shot.name} onClick={() => setView(shot)}>
        <Picture shot={shot} /><strong>{shot.profile}</strong><small>{shot.name}</small>
      </button>)}
      {visible.length > cap && <button className="secondary" onClick={() => setCap(v => v + 18)}>Показать ещё</button>}
    </div> : <Empty icon={ImageIcon}>
      <h2>{query ? 'Снимки не найдены' : 'Пока нет снимков'}</h2>
      <p>{query ? 'Попробуйте другой запрос.' : 'Нажмите F2 в игре. Здесь появятся снимки из всех сборок.'}</p>
    </Empty>}
    {view && <Modal title={view.name} close={() => setView(undefined)}><Picture shot={view} full /></Modal>}
  </>
}

export function Log({ current, open, notify, running }: Panel & { running: boolean }) {
  const [lines, setLines] = useState<string[]>([])
  const [query, setQuery] = useState('')
  const scroller = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!window.pywebview) return
    let last = ''
    let active = true
    const refresh = async () => {
      try {
        const text = await desktop().log(current.id)
        if (!active || text === last) return
        last = text
        const el = scroller.current
        const follow = !el || el.scrollHeight - el.scrollTop - el.clientHeight < 60
        setLines(text.split(/\r?\n/).slice(-600))
        if (follow) requestAnimationFrame(() => { if (scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight })
      } catch (e) { notify(errorText(e)) }
    }
    void refresh()
    const timer = running ? window.setInterval(refresh, 1500) : undefined
    return () => { active = false; clearInterval(timer) }
  }, [current.id, running])
  return <>
    <div className="toolbar row">
      <SearchBox value={query} set={setQuery} placeholder="Поиск по журналу" />
      <button className="secondary" onClick={open}><FolderOpen size={17} />Папка журналов</button>
    </div>
    {lines.length ? <div ref={scroller} className="logs">
      {lines.filter(line => line.toLowerCase().includes(query.toLowerCase())).map((line, i) =>
        <div key={i} className={logLevelClass(line)}>{consoleParts(line).map((part, j) =>
          <span key={j} style={{ color: part.color, fontWeight: part.bold ? 700 : 400 }}>{part.text}</span>)}</div>)}
    </div> : <Empty icon={Terminal}><h2>Журнал пуст</h2><p>Здесь появятся сообщения после запуска «{current.name}».</p></Empty>}
  </>
}
