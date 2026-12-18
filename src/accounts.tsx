import { useEffect, useState, type FormEvent } from 'react'
import { ArrowUpRight, Check, LoaderCircle, LogOut, Pencil } from 'lucide-react'
import { desktop, errorText, type Api, type State } from './api'
import { Modal, type EditorProps } from './dialogs'
import { Hint } from './options'
import cat from '../assets/cat.png'

export const providers = { local: 'Локальный профиль', microsoft: 'Microsoft', ely: 'Ely.by' }
type Provider = keyof typeof providers
type Online = Exclude<Provider, 'local'>

const heads = new Map<string, Promise<string | null>>()

export function AccountIcon({ provider, id }: { provider: Provider; id?: string }) {
  const [head, setHead] = useState<{ id: string; src: string }>()
  useEffect(() => {
    if (!id || provider !== 'ely' || !window.pywebview) return
    let active = true
    const request = heads.get(id) ?? desktop().account_head(id).catch(() => null)
    heads.set(id, request)
    void request.then(src => {
      if (!src) heads.delete(id)
      else if (active) setHead({ id, src })
    })
    return () => { active = false }
  }, [provider, id])
  if (head && head.id === id && provider === 'ely')
    return <img className="account-icon pixel skin-head" src={head.src} alt="" />
  if (provider === 'local') return <img className="account-icon pixel" src={cat} alt="" />
  return <span className={`account-icon ${provider}`} aria-hidden="true">
    {provider === 'microsoft' ? <i /> : 'E'}
  </span>
}

export function AccountEditor({ state, saved, close }: EditorProps) {
  const [page, setPage] = useState<Provider | 'list'>('list')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [clients, setClients] = useState({ microsoft: state.microsoftClientId, ely: state.elyClientId })
  const [nick, setNick] = useState(state.settings.nick)
  const accounts = [{ id: 'local', name: state.settings.nick, provider: 'local' as const }, ...state.accounts]
  accounts.sort((a, b) => Number(b.id === state.activeAccount) - Number(a.id === state.activeAccount))
  const title = page === 'list' ? 'Игровые профили' : page === 'local' ? providers.local : `Вход через ${providers[page]}`

  function show(next: typeof page) {
    setPage(next)
    setError('')
  }
  async function run(action: () => Promise<State>) {
    if (busy) return
    setBusy(true)
    setError('')
    try { saved(await action()) } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }
  function dismiss() {
    if (!busy) close()
    else if (page === 'microsoft' || page === 'ely') void desktop().cancel_login().catch(e => setError(errorText(e)))
  }
  function choose(id: string) {
    if (id !== state.activeAccount) void run(() => desktop().select_account(id, null))
    else if (id === 'local') show('local')
    else close()
  }
  async function open(page: Parameters<Api['account_link']>[0]) {
    try { await desktop().account_link(page) } catch (e) { setError(errorText(e)) }
  }
  function authorize(provider: Online) {
    show(provider)
    const client = clients[provider].trim()
    if (client) void run(() => provider === 'ely' ? desktop().login_ely(client) : desktop().login_microsoft(client))
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (page === 'local') void run(() => desktop().select_account('local', nick))
    else if (page !== 'list') authorize(page)
  }
  const problem = error && <p className="error" role="alert">{error}</p>
  return <Modal title={title} close={dismiss}>
    {page === 'list' ? <div className="account-menu option-stack">
      <div className="account-list">
        {accounts.map(a => {
          const current = state.activeAccount === a.id
          const local = a.provider === 'local'
          return <div key={a.id} className={`account-row ${current ? 'active' : ''}`}>
            <button type="button" className="account-entry" disabled={busy} aria-pressed={current}
              onClick={() => choose(a.id)}>
              <AccountIcon provider={a.provider} id={a.id} />
              <span><strong>{a.name}</strong><small>{providers[a.provider]}</small></span>
              {current && <Check size={18} />}
            </button>
            <button className="icon" disabled={busy} title={local ? 'Изменить игровой ник' : `Выйти из ${a.name} на этом ПК`}
              onClick={() => local ? show('local') : void run(() => desktop().forget_account(a.id))}>
              {local ? <Pencil /> : <LogOut />}
            </button>
          </div>
        })}
      </div>
      <div className="connect">
        <h3>Добавить аккаунт</h3>
        {(['microsoft', 'ely'] as const).map(provider =>
          <button key={provider} disabled={busy} className="account-entry connect-entry" onClick={() => authorize(provider)}>
            <AccountIcon provider={provider} />
            <span><strong>Авторизоваться через {providers[provider]}</strong>
              <small>{provider === 'microsoft' ? 'Minecraft: Java Edition' : 'Скины и серверы Ely.by'}</small>
            </span>
            <ArrowUpRight size={17} />
          </button>
        )}
      </div>
      {problem}
    </div> : <form onSubmit={submit} className="sign-in" autoComplete="off" aria-busy={busy}>
      {page === 'local' ? <>
        <div className="profile-input"><AccountIcon provider="local" />
          <label>Ник в игре<input autoFocus required minLength={3} maxLength={16} value={nick} disabled={busy}
            onChange={e => setNick(e.target.value)} /></label></div>
        <small>От 3 до 16 символов: латинские буквы, цифры и знак _.</small>
        <Hint>Локальный профиль подходит для одиночной игры. Для сетевой игры с проверкой лицензии выберите Microsoft.</Hint>
      </> : busy ? <div className="browser-login" role="status">
        <AccountIcon provider={page} />
        <h3>Подтвердите вход в браузере</h3>
        <p>Выберите аккаунт на сайте {providers[page]}. После подтверждения Sayori автоматически выберет игровой профиль.</p>
        <small><LoaderCircle className="spinner" size={16} />Ждём ответа от {providers[page]}…</small>
      </div> : <>
        <div className="client-setup">
          <h3>Настройка приложения {providers[page]}</h3>
          {page === 'microsoft' ?
            <p>Владельцу Sayori нужно зарегистрировать приложение для ПК с адресом возврата <code>http://localhost</code> и получить доступ к Minecraft Services.</p> :
            <p>Владельцу Sayori нужно создать в Ely.by приложение типа «Настольное приложение» и указать его публичный Client ID.</p>}
          <div className="inline">
            <button type="button" className="link" onClick={() => void open(page === 'ely' ? 'ely' : 'register')}>Создать приложение <ArrowUpRight size={14} /></button>
            {page === 'microsoft' && <button type="button" className="link" onClick={() => void open('review')}>Запрос доступа <ArrowUpRight size={14} /></button>}
          </div>
        </div>
        <label>Client ID приложения Sayori
          <input required value={clients[page]} onChange={e => setClients({ ...clients, [page]: e.target.value })}
            maxLength={page === 'ely' ? 128 : 38} spellCheck={false}
            placeholder={page === 'ely' ? 'Client ID из кабинета Ely.by' : 'xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx'} />
        </label>
        <small>Пароль и код подтверждения вводятся только на сайте {providers[page]}.</small>
      </>}
      {problem}
      <div className="actions">
        <button className="secondary" type="button" onClick={() => busy ? dismiss() : show('list')}>{busy ? 'Отмена' : 'Назад'}</button>
        {!busy && <button className="primary" disabled={page !== 'local' && !clients[page].trim()}>
          {page === 'local' ? 'Сохранить и выбрать' : <>Авторизоваться <ArrowUpRight size={16} /></>}
        </button>}
      </div>
    </form>}
  </Modal>
}
