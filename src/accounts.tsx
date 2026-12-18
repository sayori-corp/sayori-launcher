import { useRef, useState, type FormEvent } from 'react'
import { ArrowUpRight, Check, ChevronRight, LoaderCircle, LogOut, Pencil } from 'lucide-react'
import { desktop, errorText, type Api, type State } from './api'
import { Modal, type EditorProps } from './dialogs'
import { Hint } from './options'
import cat from '../assets/cat.png'

export const providers = { local: 'Локальный профиль', microsoft: 'Microsoft', ely: 'Ely.by' }
type Provider = keyof typeof providers

export function AccountIcon({ provider }: { provider: Provider }) {
  if (provider === 'local') return <img className="account-icon pixel" src={cat} alt="" />
  return <span className={`account-icon ${provider}`} aria-hidden="true">
    {provider === 'microsoft' ? <i /> : 'E'}
  </span>
}

export function AccountEditor({ state, saved, close }: EditorProps) {
  const [page, setPage] = useState<Provider | 'list'>('list')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [client, setClient] = useState(state.microsoftClientId)
  const [nick, setNick] = useState(state.settings.nick)
  const password = useRef<HTMLInputElement>(null)
  const code = useRef<HTMLInputElement>(null)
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
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (page === 'local') void run(() => desktop().select_account('local', nick))
    if (page === 'microsoft') void run(() => desktop().login_microsoft(client.trim()))
    if (page === 'ely') {
      const login = (e.currentTarget.elements.namedItem('login') as HTMLInputElement).value
      void run(() => desktop().login_ely(login, password.current!.value, code.current!.value))
      password.current!.value = ''
      code.current!.value = ''
    }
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
              <AccountIcon provider={a.provider} />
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
        {(['microsoft', 'ely'] as const).map(provider => <button key={provider} disabled={busy}
          className="account-entry" onClick={() => show(provider)}>
          <AccountIcon provider={provider} />
          <span><strong>{providers[provider]}</strong>
            <small>{provider === 'microsoft' ? 'Minecraft: Java Edition' : 'Скины и серверы Ely.by'}</small>
          </span>
          <ChevronRight size={18} />
        </button>)}
      </div>
      {problem}
    </div> : <form onSubmit={submit} className="sign-in" autoComplete="off" aria-busy={busy}>
      {page === 'local' ? <>
        <div className="profile-input"><AccountIcon provider="local" />
          <label>Ник в игре<input autoFocus required minLength={3} maxLength={16} value={nick} disabled={busy}
            onChange={e => setNick(e.target.value)} /></label></div>
        <small>От 3 до 16 символов: латинские буквы, цифры и знак _.</small>
        <Hint>Локальный профиль подходит для одиночной игры. Для сетевой игры с проверкой лицензии выберите Microsoft.</Hint>
      </> : page === 'microsoft' ? <>
        <p>В браузере выберите аккаунт Microsoft с доступом к Minecraft: Java Edition.</p>
        <details open={!state.microsoftClientId} className="client-setup">
          <summary>Настройка приложения Microsoft</summary>
          <label>Client ID приложения Sayori
            <input required value={client} onChange={e => setClient(e.target.value)} disabled={busy} maxLength={38}
              placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" spellCheck={false} />
          </label>
          <p>Владельцу лаунчера нужно зарегистрировать приложение для ПК с адресом возврата <code>http://localhost</code> и получить доступ к Minecraft Services.</p>
          <div className="inline">
            <button type="button" className="link" onClick={() => void open('register')}>Регистрация <ArrowUpRight size={14} /></button>
            <button type="button" className="link" onClick={() => void open('review')}>Запрос доступа <ArrowUpRight size={14} /></button>
          </div>
        </details>
      </> : <>
        <label>Ник или почта Ely.by<input name="login" autoFocus required maxLength={254} disabled={busy} spellCheck={false} /></label>
        <label>Пароль<input ref={password} type="password" required disabled={busy} autoComplete="off" /></label>
        <label>Код 2FA<input ref={code} type="text" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code"
          placeholder="Если включена двухфакторная защита" disabled={busy} /></label>
        <Hint>Данные входа отправляются напрямую в Ely.by. Sayori не сохраняет пароль.</Hint>
      </>}
      {problem}
      <div className="actions">
        {page === 'ely' && !busy && <button className="link" type="button" onClick={() => void open('ely')}>Регистрация <ArrowUpRight size={14} /></button>}
        <button className="secondary" type="button" onClick={() => busy ? dismiss() : show('list')}>{busy ? 'Отмена' : 'Назад'}</button>
        <button className="primary" disabled={busy || (page === 'microsoft' && !client.trim())}>
          {busy ? <><LoaderCircle className="spinner" size={16} />{page === 'microsoft' ? 'Ждём входа' : 'Подключение'}</> :
            page === 'local' ? 'Сохранить и выбрать' : page === 'microsoft' ? 'Открыть Microsoft' : 'Войти'}
        </button>
      </div>
    </form>}
  </Modal>
}
