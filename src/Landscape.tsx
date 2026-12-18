import { useEffect, useRef } from 'react'
import { themes } from './api'

type Theme = keyof typeof themes
const { sin, cos, round, PI } = Math
const stars = [[237, 3], [301, 23], [368, 19], [394, 45], [239, 48], [257, 11], [283, 35]]
const lamps = {
  sakura: [[395, 119], [466, 119], [494, 113]],
  taiga: [[418, 145], [436, 145]],
  dusk: [[417, 141], [435, 141]],
}

// Coordinates are in the original 544 × 238 artwork. Keep the shoreline still.
function paint(ctx: CanvasRenderingContext2D, art: HTMLImageElement, theme: Theme, t: number) {
  const forest = theme === 'taiga'
  const spring = theme === 'sakura'
  ctx.clearRect(0, 0, art.naturalWidth, art.naturalHeight)
  for (let y = 152; y < 224; y++) {
    const depth = y - 152
    const x = round((forest ? 273 : 282) + depth * .68)
    const right = round(Math.min(374 + Math.max(0, depth - 34) * 2, 370 + (223 - y) * 2))
    const shift = round((1.3 + depth / 50) * sin(t * 2.2 + y * .41) + sin(y * 2.8 - t * 1.7))
    ctx.drawImage(art, x + shift, y, right - x, 1, x, y, right - x, 1)
  }
  function glow(x: number, y: number, radius: number, color: string, alpha: number) {
    const light = ctx.createRadialGradient(x, y, 0, x, y, radius)
    light.addColorStop(0, color)
    light.addColorStop(1, color + '00')
    ctx.globalAlpha = alpha
    ctx.fillStyle = light
    ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2)
  }
  ctx.globalCompositeOperation = 'screen'
  if (forest) {
    // Narrow vertical bands form a wave that fades into the mountain ridge.
    const sky = ctx.createLinearGradient(0, 0, 0, 66)
    sky.addColorStop(0, '#58eaff00')
    sky.addColorStop(.58, '#60ffcc')
    sky.addColorStop(1, '#70ffed00')
    ctx.fillStyle = sky
    for (let x = 200; x < 544; x += 2) {
      const wave = sin(x * .032 - t * .55) + .4 * cos(x * .07 + t * .45)
      ctx.globalAlpha = (.18 + .09 * wave + .04 * sin(x * .35 + t)) * Math.min(1, (x - 200) / 80)
      ctx.fillRect(x, 0, 2, round(46 + 10 * wave))
    }
  }
  for (const [x, y] of lamps[theme]) {
    glow(x, y, 23, '#ff873d', .38 + .12 * sin(t * 2 + x) + .06 * cos(t * 4.3 + x))
  }
  for (const [x, y] of stars) {
    if (spring && x > 360) continue
    const shimmer = (.5 + .5 * sin(t * (1 + y % 4 * .37) + x)) ** 3
    glow(x, y, 7, '#fff4fa', .65 * shimmer)
    ctx.fillStyle = '#fffaff'
    ctx.globalAlpha = shimmer
    ctx.fillRect(x - 3, y, 7, 1)
    ctx.fillRect(x, y - 3, 1, 7)
  }
  if (theme === 'dusk') {
    const flight = (t + 8) % 11
    if (flight < 1.4) {
      ctx.fillStyle = '#fff4ec'
      for (let i = 0; i < 32; i++) {
        ctx.globalAlpha = sin(PI * flight / 1.4) * (1 - i / 32) ** 2
        ctx.fillRect(round(460 - flight * 79 + i), round(3 + flight * 32 - i * .4), 2, 1)
      }
    }
  }
  if (spring) {
    ctx.globalCompositeOperation = 'source-over'
    for (let i = 0; i < 31; i++) {
      const phase = (t / (11 + i % 9) + i * .618) % 1
      const sway = t * 1.6 + i * 5
      const x = round((i * 149 + phase * 125 + 12 * sin(sway) + 580) % 580) - 16
      const y = round(phase * 252 - 8 + 4 * cos(sway))
      ctx.globalAlpha = .85 * sin(PI * phase) ** .5
      ctx.fillStyle = i % 3 ? '#ff9bcf' : '#ffe3f1'
      ctx.fillRect(x, y, 1 + round(2 * Math.abs(cos(sway))), 1)
      if (i % 3) ctx.fillRect(x + round(sin(sway)), y + 1, 2, 1)
    }
  } else {
    for (let i = 0; i < 17; i++) {
      const x = round(224 + i * 83 % 300 + 9 * sin(t * .49 + i))
      const y = round(138 + i * 47 % 80 + 6 * cos(t * .71 + i))
      const pulse = (.5 + .5 * sin(t * 1.6 + i * 13.7)) ** 2
      glow(x, y, 5, forest ? '#ffbf52' : '#ff86d9', .5 * pulse)
      ctx.fillStyle = '#ffeac2'
      ctx.globalAlpha = pulse
      ctx.fillRect(x, y, 1, 1)
    }
  }
  ctx.globalAlpha = 1
  ctx.globalCompositeOperation = 'source-over'
}

export function Landscape({ theme, still }: { theme: Theme; still: boolean }) {
  const image = useRef<HTMLImageElement>(null)
  const overlay = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const art = image.current!
    const ctx = overlay.current?.getContext('2d')
    if (!ctx) return
    let timer: number | undefined
    function update() {
      window.clearTimeout(timer)
      if (document.hidden || !art.naturalWidth || !ctx) return
      paint(ctx, art, theme, performance.now() / 1000)
      timer = window.setTimeout(update, 1000 / 24)
    }
    art.addEventListener('load', update)
    document.addEventListener('visibilitychange', update)
    update()
    return () => {
      window.clearTimeout(timer)
      art.removeEventListener('load', update)
      document.removeEventListener('visibilitychange', update)
    }
  }, [theme, still])
  return <>
    <img ref={image} className="landscape pixel" src={themes[theme].art} alt="" />
    {!still && <canvas ref={overlay} className="landscape pixel" width={544} height={238} aria-hidden="true" />}
  </>
}
