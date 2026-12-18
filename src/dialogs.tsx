import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Box, FolderOpen, Layers3, Monitor, Settings2, Trash2, X } from 'lucide-react'
import { desktop, errorText, pageNames, type Page, type Profile, type State, type VideoSettings } from './api'
import { BuildFields, Choice, defaultBuild, Hint, Sections, Toggle, useCatalog, VideoFields } from './options'

export function Modal({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const node = ref.current!
    node.showModal()
    return () => node.close()
  }, [])
  return <dialog ref={ref} aria-label={title} onCancel={e => { e.preventDefault(); close() }} onClick={e => {
    if (e.target === e.currentTarget) close()
  }}>
    <div className="dialog-panel">
      <div className="row dialog-heading"><h2>{title}</h2><button className="icon" onClick={close} aria-label="Закрыть"><X /></button></div>
      {children}
    </div>
  </dialog>
}

export interface EditorProps {
  state: State
  close: () => void
  saved: (next: State) => void
}

export function BuildEditor({ state, profile, forMods, close, saved }: EditorProps & { profile?: Profile; forMods?: string }) {
  const [section, setSection] = useState(0)
  const catalog = useCatalog(state, !profile)
  const [draft, setDraft] = useState<Profile>(profile ?? {
    id: '', name: '', ...defaultBuild(state),
    ...(forMods && { version: forMods, loader: 'fabric' as const }),
  })
  const [custom, setCustom] = useState(!!profile?.game)
  const [video, setVideo] = useState<VideoSettings>(() => {
    const { resolution, mode, maxFps, renderDistance, vsync } = profile?.game ?? state.settings
    return { resolution, mode, maxFps, renderDistance, vsync }
  })
  const [error, setError] = useState('')
  const [removing, setRemoving] = useState(false)
  const [saving, setSaving] = useState(false)
  function patch(changes: Partial<Profile>) { setDraft(d => ({ ...d, ...changes })) }

  async function submit() {
    if (!removing && (!draft.name.trim() || !profile && !catalog.compatible(draft))) {
      setSection(0)
      setError(draft.name.trim() ? '' : 'Введите название сборки.')
      return
    }
    setSaving(true)
    try {
      saved(await (removing ? desktop().remove(draft.id) : desktop().save_profile({ ...draft, game: custom ? video : null })))
    } catch (e) {
      setError(errorText(e))
      setSaving(false)
    }
  }

  return <Modal title={removing ? 'Убрать сборку?' : profile ? 'Настройки сборки' : 'Новая сборка'} close={close}>
    <form className={removing ? '' : 'editor'} onSubmit={e => { e.preventDefault(); void submit() }}>
      {removing ? <p>«{draft.name}» исчезнет из списка. Миры и другие файлы останутся в папке <strong>profiles\{draft.id}</strong>.</p> :
        <>
          <Sections items={[['Сборка', Box], ['Параметры игры', Monitor]]} selected={section} change={setSection} />
          <div className="editor-body option-stack" key={section}>
            {section === 0 ? <>
              <label>Название<input autoFocus required maxLength={32} placeholder="Моя сборка"
                value={draft.name} onChange={e => { patch({ name: e.target.value }); setError('') }} /></label>
              <BuildFields build={draft} change={patch} catalog={catalog} locked={!!profile} />
            </> : <>
              <Toggle label="Отдельные настройки для этой сборки" value={custom} change={setCustom} />
              <VideoFields video={custom ? video : state.settings} disabled={!custom}
                change={changes => setVideo({ ...video, ...changes })} />
              <Hint>{custom ? 'Эти параметры применяются только при запуске этой сборки.' :
                'Используются общие настройки игры. Включите переключатель, чтобы задать свои.'}</Hint>
            </>}
          </div>
        </>}
      {error && <p className="error">{error}</p>}
      <div className="actions">
        {profile && !removing && state.profiles.length > 1 &&
          <button type="button" className="icon danger" title="Убрать из списка" onClick={() => setRemoving(true)}><Trash2 /></button>}
        <button type="button" className="secondary" onClick={close}>Отмена</button>
        <button disabled={saving || (!profile && section === 0 && !catalog.compatible(draft))} className="primary">
          {removing ? 'Убрать' : profile ? 'Сохранить' : 'Создать сборку'}</button>
      </div>
    </form>
  </Modal>
}

export function Preferences({ state, close, saved, updates }: EditorProps & { updates: ReactNode }) {
  const [section, setSection] = useState(0)
  const [draft, setDraft] = useState(state.settings)
  const [build, setBuild] = useState(() => defaultBuild(state))
  const catalog = useCatalog(state, section === 2)
  const [error, setError] = useState('')
  async function submit() {
    if (!catalog.compatible(build)) {
      setSection(2)
      return
    }
    try {
      saved(await desktop().settings({
        ...draft, defaultLoader: build.loader, defaultVersion: build.version,
        defaultTheme: build.theme, defaultRam: build.ram,
      }))
    } catch (e) { setError(errorText(e)) }
  }
  return <Modal title="Настройки" close={close}>
    <form className="editor" onSubmit={e => { e.preventDefault(); void submit() }}>
        <Sections items={[['Игра', Monitor], ['Лаунчер', Settings2], ['Новые сборки', Layers3]]}
          selected={section} change={setSection} />
        <div className="editor-body option-stack" key={section}>
          {section === 0 ? <>
            <VideoFields video={draft} change={changes => setDraft({ ...draft, ...changes })} />
            <Hint>Параметры применяются при запуске Minecraft. «Как в игре» сохраняет текущее значение из настроек самой игры.</Hint>
          </> : section === 1 ? <>
            <div className="fields">
              <Choice label="Стартовая страница" value={draft.startPage} change={v => setDraft({ ...draft, startPage: v as Page })}>
                {pageNames.map(page => <option key={page}>{page}</option>)}
              </Choice>
              <Choice label="Параллельные загрузки" value={draft.downloads} change={v => setDraft({ ...draft, downloads: Number(v) })}>
                {[4, 8, 10, 16].map(n => <option key={n} value={n}>{n} {n === 4 ? 'файла' : 'файлов'}</option>)}
              </Choice>
            </div>
            <div className="toggles">
              <Toggle label="Свернуть Sayori при запуске игры" value={draft.minimize} change={minimize => setDraft({ ...draft, minimize })} />
              <Toggle label="Открывать журнал при запуске игры" value={draft.openLog} change={openLog => setDraft({ ...draft, openLog })} />
              <Toggle label="Отключить анимации интерфейса" value={draft.reduceMotion} change={reduceMotion => setDraft({ ...draft, reduceMotion })} />
              <Toggle label="Показывать активность Sayori в Discord" value={draft.discordPresence} change={discordPresence => setDraft({ ...draft, discordPresence })} />
            </div>
            <div><h3>Папка игры</h3><button type="button" className="path" onClick={async () => {
              try { await desktop().open_folder('root', state.selected) } catch (e) { setError(errorText(e)) }
            }}><FolderOpen size={18} />{state.path}</button></div>
            {updates}
            <p className="about">На основе Millida Launcher 2.22.0 · GPL-3.0-only</p>
          </> : <>
            <BuildFields build={build} catalog={catalog} change={changes => setBuild({ ...build, ...changes })} />
            <Hint>Эти значения будут подставляться при создании сборки. Их можно изменить в любой момент до сохранения.</Hint>
          </>}
        </div>
      {error && <p className="error">{error}</p>}
      <div className="actions"><button type="button" className="secondary" onClick={close}>Отмена</button>
        <button className="primary" disabled={section === 2 && !catalog.compatible(build)}>Сохранить</button></div>
    </form>
  </Modal>
}
