import { useEffect, useState, type ReactNode } from 'react'
import { Check, ChevronDown, Info, type LucideIcon } from 'lucide-react'
import { maxRamGb } from './lib/ram'
import optifine from '../optifine.json'
import {
  desktop, loaders, themes, type Loader, type LoaderVersions, type Profile, type State, type VideoSettings,
} from './api'

export function Sections({ items, selected, change }: {
  items: [string, LucideIcon][]; selected: number; change: (index: number) => void
}) {
  return <div className="sections segmented">
    {items.map(([label, Icon], index) => <button key={label} type="button" aria-pressed={selected === index}
      onClick={() => change(index)}><Icon size={17} />{label}</button>)}
  </div>
}

export function Choice({ label, value, change, disabled, children }: {
  label: string; value: string | number; change: (value: string) => void; disabled?: boolean; children: ReactNode
}) {
  return <label>{label}<span className="select">
    <select value={value} disabled={disabled} onChange={event => change(event.target.value)}>{children}</select>
    <ChevronDown />
  </span></label>
}

export function Toggle({ label, value, change }: { label: string; value: boolean; change: (value: boolean) => void }) {
  return <label className="row">{label}
    <input type="checkbox" className="switch" checked={value} onChange={event => change(event.target.checked)} />
  </label>
}

export function Hint({ children }: { children: ReactNode }) {
  return <div className="hint"><Info size={16} /><span>{children}</span></div>
}

export function VideoFields({ video, change, disabled }: {
  video: VideoSettings; change: (patch: Partial<VideoSettings>) => void; disabled?: boolean
}) {
  return <fieldset className="option-stack" disabled={disabled}>
    <div className="fields">
      <Choice label="Режим экрана" value={video.mode} change={mode => change({ mode })}>
        <option value="auto">Как в игре</option>
        <option value="windowed">В окне</option>
        <option value="fullscreen">На весь экран</option>
      </Choice>
      <Choice label="Размер окна игры" value={video.resolution} disabled={video.mode === 'fullscreen'}
        change={resolution => change({ resolution })}>
        <option value="auto">По умолчанию</option>
        {['854x480', '1280x720', '1366x768', '1600x900', '1920x1080', '2560x1440', '3840x2160'].map(res =>
          <option key={res} value={res}>{res.replace('x', ' × ')}</option>)}
      </Choice>
      <Choice label="Ограничение FPS" value={video.maxFps} change={v => change({ maxFps: Number(v) })}>
        <option value={0}>Как в игре</option>
        {[30, 60, 90, 120, 144, 165, 240].map(n => <option key={n} value={n}>{n} FPS</option>)}
        <option value={260}>Без ограничений</option>
      </Choice>
      <Choice label="Дальность прорисовки" value={video.renderDistance} change={v => change({ renderDistance: Number(v) })}>
        <option value={0}>Как в игре</option>
        {[4, 6, 8, 10, 12, 16, 20, 24, 32].map(n =>
          <option key={n} value={n}>{n} {n === 4 || n === 24 || n === 32 ? 'чанка' : 'чанков'}</option>)}
      </Choice>
    </div>
    <Choice label="Вертикальная синхронизация" value={video.vsync} change={vsync => change({ vsync })}>
      <option value="auto">Как в игре</option>
      <option value="on">Включена</option>
      <option value="off">Выключена</option>
    </Choice>
  </fieldset>
}

type Build = Pick<Profile, 'version' | 'loader' | 'theme' | 'ram'>
const builds: Record<string, { build: string }> = optifine

export function defaultBuild({ settings, totalRamMb }: State): Build {
  return {
    version: settings.defaultVersion, loader: settings.defaultLoader, theme: settings.defaultTheme,
    ram: Math.min(settings.defaultRam, maxRamGb(totalRamMb)),
  }
}

export function useCatalog(state: State, enabled: boolean) {
  const [versions, setVersions] = useState<string[]>([])
  const [availability, setAvailability] = useState<LoaderVersions>({})
  const [cached, setCached] = useState(false)
  useEffect(() => {
    if (!enabled || versions.length || !window.pywebview) return
    desktop().versions().then(list => {
      setVersions(list.versions)
      setCached(list.cached)
    }).catch(() => setCached(true))
    desktop().loader_versions().then(setAvailability).catch(() => setAvailability({}))
  }, [enabled, versions.length])
  function compatible({ loader, version }: Pick<Build, 'loader' | 'version'>) {
    if (loader === 'vanilla') return true
    if (loader === 'optifine') return !!builds[version]
    return availability[loader]?.includes(version) ?? true
  }
  const choices = [...new Set([...versions, state.settings.defaultVersion, ...state.profiles.map(p => p.version)])]
  return { choices, cached, compatible, max: maxRamGb(state.totalRamMb) }
}

export function BuildFields({ build, change, catalog, locked }: {
  build: Build; change: (patch: Partial<Build>) => void; catalog: ReturnType<typeof useCatalog>; locked?: boolean
}) {
  const { version, loader, ram, theme } = build
  const { choices, cached, compatible, max } = catalog
  const edition = builds[version]?.build
  const percent = 100 * (ram - 1) / Math.max(1, max - 1)
  return <>
    <div className="fields">
      <Choice label="Версия Minecraft" disabled={locked} value={version} change={version => change({ version })}>
        {choices.map(v => <option key={v} value={v}>{v}</option>)}
      </Choice>
      <Choice label="Загрузчик" disabled={locked} value={loader} change={v => change({ loader: v as Loader })}>
        {Object.entries(loaders).map(([id, name]) => {
          const available = compatible({ loader: id as Loader, version })
          return <option key={id} value={id} disabled={!available}>{name}{!available && ' · недоступен'}</option>
        })}
      </Choice>
    </div>
    {locked ? <small>Для другой версии или загрузчика создайте новую сборку.</small> :
      !compatible(build) ? <small className="error">Для Minecraft {version} нет {loaders[loader]}. Измените версию или загрузчик.</small> :
      loader === 'optifine' ? <small>OptiFine HD U {edition.replace('_', ' ')}{edition.includes('_pre') && ' · Предварительная версия'} · Поддержка шейдеров</small> :
      (loader === 'quilt' || loader === 'fabric') && <small>{loaders[loader]} · Автоподбор стабильной версии и моды с Modrinth</small>}
    {cached && <small>Версии из кеша. Для первой установки нужен интернет.</small>}
    <label className="memory"><span className="row">Оперативная память <b>{ram} ГБ</b></span>
      <input type="range" min={1} max={max} value={ram} aria-valuetext={`${ram} ГБ`}
        style={{ background: `linear-gradient(to right, var(--accent) ${percent}%, #464255 ${percent}%)` }}
        onChange={e => change({ ram: Number(e.target.value) })} />
    </label>
    <fieldset><legend>Обложка</legend><div className="covers">
      {Object.entries(themes).map(([id, t]) =>
        <button type="button" key={id} title={t.title} aria-pressed={theme === id}
          onClick={() => change({ theme: id as Build['theme'] })}>
          <img src={t.art} alt="" /><span>{t.title}</span>{theme === id && <Check size={16} />}
        </button>)}
    </div></fieldset>
  </>
}
