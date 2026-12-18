import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  ArrowUpRight, Check, ChevronDown, Download, FolderOpen, Image as ImageIcon, LoaderCircle, Puzzle,
  RefreshCw, Search, Terminal, type LucideIcon,
} from 'lucide-react'
import { consoleParts, logLevelClass } from './lib/ansi'
import { filterShots } from './lib/shotFilter'
import { desktop, errorText, loaderName, type Hit, type Mod, type ModPage, type Profile, type Shot } from './api'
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

const categories = {
  '': 'Все категории', optimization: 'Оптимизация', utility: 'Утилиты', adventure: 'Приключения',
  equipment: 'Снаряжение', worldgen: 'Генерация мира', decoration: 'Декор', magic: 'Магия',
  technology: 'Технологии', mobs: 'Мобы', library: 'Библиотеки', food: 'Еда', storage: 'Хранение', transportation: 'Транспорт',
}
const sorts = { relevance: 'По релевантности', downloads: 'По загрузкам', updated: 'По обновлению', newest: 'Сначала новые' }
const downloads = new Intl.NumberFormat('ru-RU', { notation: 'compact', maximumFractionDigits: 1 })

function ModFilter({ label, options, value, change }: {
  label: string; options: Record<string, string>; value: string; change: (value: string) => void
}) {
  return <span className="select">
    <select aria-label={label} value={value} onChange={e => change(e.target.value)}>
      {Object.entries(options).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select><ChevronDown />
  </span>
}

function ModIcon({ hit }: { hit: Hit }) {
  const [failed, setFailed] = useState(false)
  return !failed && hit.icon.startsWith('https://cdn.modrinth.com/') ?
    <img src={hit.icon} alt="" loading="lazy" onError={() => setFailed(true)} /> : <Puzzle size={40} />
}

export function Mods({ current, open, notify, add, locked, setInstalling }: Panel & {
  add: () => void; locked: boolean; setInstalling: (v: boolean) => void
}) {
  const [local, setLocal] = useState<{ pid: string; files: Mod[] }>()
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [sort, setSort] = useState('relevance')
  const [catalog, setCatalog] = useState(true)
  const [installing, setProject] = useState('')
  const pid = current.id
  const supported = current.loader === 'fabric' || current.loader === 'quilt'
  const files = supported && local?.pid === pid ? local.files : []
  const revision = useRef(0)
  async function refresh() {
    const request = ++revision.current
    try {
      const files = await desktop().mod_list(pid)
      if (request === revision.current) setLocal({ pid, files })
    } catch (e) { if (request === revision.current) notify(errorText(e)) }
  }
  useEffect(() => {
    if (window.pywebview && supported) void refresh()
    return () => { revision.current++ }
  }, [pid, supported, locked])
  useEffect(() => { setCatalog(true) }, [pid])
  async function install(hit: Hit) {
    setProject(hit.id)
    setInstalling(true)
    try {
      const jars = await desktop().mod_install(pid, hit.id)
      notify(`${hit.name} · установлено файлов: ${jars.length}`)
    } catch (e) { notify(errorText(e)) }
    finally { setInstalling(false); setProject('') }
  }
  return <>
    <div className="toolbar row mod-toolbar">
      <div className="segmented">
        <button aria-pressed={catalog} onClick={() => setCatalog(true)}><Puzzle size={16} />Modrinth</button>
        {supported && <button aria-pressed={!catalog} onClick={() => setCatalog(false)}>Установлено · {files.length}</button>}
        {current.loader === 'optifine' && <button onClick={open} title="Папка шейдеров OptiFine">
          <FolderOpen size={16} />Шейдеры</button>}
      </div>
      {catalog ? <SearchBox placeholder="Найти мод на Modrinth" value={query} set={v => setQuery(v.slice(0, 100))} /> :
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
            try { setLocal({ pid, files: await desktop().mod_toggle(pid, mod.file) }) } catch (e) { notify(errorText(e)) }
          }} />
        </label>))}
    {catalog && <>
      {!supported && <div className="mod-preview row">
        <p>Показаны моды для Fabric {current.version}. Для установки выберите сборку Fabric или Quilt.</p>
        <button className="secondary" disabled={locked} onClick={add}>Создать сборку</button>
      </div>}
      <div className="mod-filters row">
        <small>{supported ? loaderName(current) : 'Fabric'} · {current.version}</small>
        <div className="inline">
          <ModFilter label="Категория" options={categories} value={category} change={setCategory} />
          <ModFilter label="Сортировка" options={sorts} value={sort} change={setSort} />
        </div>
      </div>
      <ModCatalog key={JSON.stringify([pid, query.trim(), category, sort])} pid={pid} query={query.trim()}
        category={category} sort={sort} notify={notify} files={files} locked={locked} supported={supported}
        installing={installing} install={install} clear={() => { setQuery(''); setCategory('') }} />
    </>}
  </>
}

function ModCatalog({ pid, query, category, sort, notify, files, locked, supported, installing, install, clear }: {
  pid: string; query: string; category: string; sort: string; notify: Panel['notify']
  files: Mod[]; locked: boolean; supported: boolean; installing: string; install: (hit: Hit) => void; clear: () => void
}) {
  const [results, setResults] = useState<ModPage>()
  const [offset, setOffset] = useState(0)
  const [retry, setRetry] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    const timer = window.setTimeout(async () => {
      try {
        const page = await desktop().mod_search(pid, query, category, sort, offset)
        if (active) setResults(old => {
          if (!offset || !old) return page
          const seen = new Set(old.hits.map(hit => hit.id))
          return { ...page, hits: [...old.hits, ...page.hits.filter(hit => !seen.has(hit.id))] }
        })
      } catch (e) {
        if (active) setError(errorText(e))
      } finally {
        if (active) setLoading(false)
      }
    }, !offset && query ? 320 : 0)
    return () => { active = false; clearTimeout(timer) }
  }, [pid, query, category, sort, offset, retry])
  async function visit(hit: Hit) {
    try { await desktop().mod_page(hit.id) } catch (e) { notify(errorText(e)) }
  }
  const list = results?.hits ?? []
  const next = results?.next
  return <>
      {list.map(hit => {
        const present = files.find(m => m.id === hit.id)
        return <div className="list-item mod-result" key={hit.id}>
          <ModIcon hit={hit} />
          <div>
            <button className="mod-title" title={`Открыть ${hit.name} на Modrinth`} onClick={() => visit(hit)}>
              <strong>{hit.name}</strong><ArrowUpRight size={15} />
            </button>
            <small>{hit.author} · <Download size={12} /> {downloads.format(hit.downloads)}</small>
            <p title={hit.description}>{hit.description}</p>
          </div>
          {supported ? <button className="secondary" disabled={locked || !!present} onClick={() => install(hit)}>
            {present ? <><Check size={16} />{present.enabled ? 'Установлен' : 'Отключён'}</> :
              installing === hit.id ? <><LoaderCircle className="spinner" size={16} />Установка…</> :
                <><Download size={16} />Установить</>}
          </button> : <button className="secondary" onClick={() => visit(hit)}>Подробнее <ArrowUpRight size={15} /></button>}
        </div>
      })}
      {error ? <div className="mod-more"><p>{error}</p>
        <button className="secondary" onClick={() => setRetry(retry + 1)}><RefreshCw size={16} />Повторить</button></div> :
        loading ? <div className="mod-more" role="status"><LoaderCircle className="spinner" size={19} />Загрузка модов…</div> :
        !list.length ? <Empty icon={Search}><h2>Нет подходящих модов</h2>
          <p>Попробуйте другой запрос, категорию или версию игры.</p>
          {(query || category) && <button className="secondary" onClick={clear}>Сбросить фильтры</button>}
        </Empty> :
        next != null && <div className="mod-more">
          <small>{list.length} из {results?.total.toLocaleString('ru-RU')}</small>
          <button className="secondary" onClick={() => setOffset(next)}>Показать ещё <ChevronDown size={16} /></button>
        </div>}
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
