import defaults from '../defaults.json'
import sakura from '../assets/sakura.png'
import taiga from '../assets/taiga.png'
import dusk from '../assets/dusk.png'
import pink from '../assets/block-sakura.png'
import green from '../assets/block-taiga.png'
import purple from '../assets/block-dusk.png'

export const themes = {
  sakura: { title: 'Сакура', art: sakura, block: pink },
  taiga: { title: 'Тайга', art: taiga, block: green },
  dusk: { title: 'Сумерки', art: dusk, block: purple },
}

export const loaders = { vanilla: 'Vanilla', fabric: 'Fabric', quilt: 'Quilt', optifine: 'OptiFine' }
export type Loader = keyof typeof loaders
export type LoaderVersions = Partial<Record<'fabric' | 'quilt', string[] | null>>
export const pageNames = ['Главная', 'Сборки', 'Моды', 'Галерея', 'Журнал'] as const
export type Page = typeof pageNames[number]
export type Settings = typeof defaults.settings & {
  defaultLoader: Loader
  defaultTheme: keyof typeof themes
  startPage: Page
}
export type VideoSettings = Pick<Settings, 'resolution' | 'mode' | 'maxFps' | 'renderDistance' | 'vsync'>

export interface Profile {
  id: string
  name: string
  version: string
  loader: Loader
  ram: number
  theme: keyof typeof themes
  game?: VideoSettings | null
}

export interface Account {
  id: string
  name: string
  provider: 'microsoft' | 'ely'
}

export interface State {
  selected: string
  profiles: Profile[]
  settings: Settings
  path: string
  totalRamMb: number
  activeAccount: string
  accounts: Account[]
  microsoftClientId: string
  elyClientId: string
}
export interface Status {
  phase: 'idle' | 'preparing' | 'running' | 'error'
  pct?: number
  label?: string
  msg?: string
}
export interface Shot { name: string; pid: string; profile: string; time: number }
export interface Mod { file: string; enabled: boolean; id: string; bytes: number }
export interface Hit { id: string; name: string; author: string; icon: string; description: string; downloads: number }
export interface ModPage { hits: Hit[]; total: number; next: number | null }
type Folder = 'root' | 'profile' | 'logs' | 'screenshots' | 'mods' | 'shaderpacks'

export interface Api {
  state(): Promise<State>
  check_update(): Promise<string | null>
  install_update(version: string): Promise<void>
  login_microsoft(client: string): Promise<State>
  login_ely(client: string): Promise<State>
  cancel_login(): Promise<void>
  select_account(key: string, nick: string | null): Promise<State>
  account_head(key: string): Promise<string | null>
  forget_account(key: string): Promise<State>
  account_link(page: 'register' | 'review' | 'ely'): Promise<void>
  settings(changes: Settings): Promise<State>
  versions(): Promise<{ versions: string[]; cached: boolean }>
  loader_versions(): Promise<LoaderVersions>
  select(pid: string): Promise<State>
  save_profile(profile: Profile): Promise<State>
  remove(pid: string): Promise<State>
  open_folder(kind: Folder, pid: string): Promise<void>
  launch(): Promise<Status>
  status(): Promise<Status>
  stop(): Promise<void>
  window_action(action: 'minimize' | 'maximize' | 'close'): Promise<void>
  log(pid: string): Promise<string>
  mod_list(pid: string): Promise<Mod[]>
  mod_toggle(pid: string, file: string): Promise<Mod[]>
  mod_search(pid: string, query: string, category: string, sort: string, offset: number): Promise<ModPage>
  mod_page(project: string): Promise<void>
  mod_install(pid: string, project: string): Promise<string[]>
  screenshots(): Promise<Shot[]>
  picture(pid: string, name: string, full: boolean): Promise<string>
}

declare global {
  interface Window { pywebview?: { api: Api } }
}

export const loaderName = (profile: Profile) => loaders[profile.loader]
export const errorText = (err: unknown) => err instanceof Error ? err.message : String(err)

// A browser can preview the layout. File operations and launching always require the desktop bridge.
export const preview = {
  ...defaults, path: '%APPDATA%\\Sayori\\minecraft', totalRamMb: 8192,
  activeAccount: 'local', accounts: [], microsoftClientId: '', elyClientId: '',
} as State
export function desktop() {
  if (!window.pywebview?.api) throw new Error('Для этого откройте Sayori.exe.')
  return window.pywebview.api
}
