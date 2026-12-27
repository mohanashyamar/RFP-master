import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { BRAND_LOGO_LABEL, BRAND_LOGO_SIZES, BrandLogo } from './BrandLogo'

const gradientIds = (svg) =>
  [...svg.querySelectorAll('linearGradient')].map((gradient) => gradient.id)

const referencedIds = (svg) =>
  [...svg.querySelectorAll('[fill^="url(#"], [clip-path^="url(#"]')].map((node) =>
    (node.getAttribute('fill') ?? node.getAttribute('clip-path')).slice(5, -1),
  )

describe('BrandLogo', () => {
  afterEach(() => {
    cleanup()
  })

  it('renders the connected-nodes mark at the default 44px auth size', () => {
    render(<BrandLogo />)
    const logo = screen.getByTestId('brand-logo')

    expect(logo.tagName.toLowerCase()).toBe('svg')
    expect(logo).toHaveAttribute('viewBox', '0 0 64 64')
    expect(logo).toHaveAttribute('width', String(BRAND_LOGO_SIZES.md))
    expect(logo).toHaveAttribute('height', '44')
    expect(logo.querySelectorAll('circle')).toHaveLength(4)
    expect(logo.querySelectorAll('line')).toHaveLength(3)
  })

  it.each([
    ['sm', 32],
    ['md', 44],
    ['lg', 64],
    [40, 40],
    [16, 16],
  ])('resolves size %s to %ipx', (size, expected) => {
    render(<BrandLogo size={size} />)
    const logo = screen.getByTestId('brand-logo')

    expect(logo).toHaveAttribute('width', String(expected))
    expect(logo).toHaveAttribute('height', String(expected))
  })

  it.each([0, -12, Number.NaN, 'huge'])('falls back to the default size for invalid size %s', (size) => {
    render(<BrandLogo size={size} />)

    expect(screen.getByTestId('brand-logo')).toHaveAttribute('width', '44')
  })

  it('gives every instance unique, url-safe gradient and clip IDs', () => {
    render(
      <>
        <BrandLogo />
        <BrandLogo size="sm" />
        <BrandLogo size="lg" decorative={false} />
      </>,
    )
    const logos = screen.getAllByTestId('brand-logo')
    expect(logos).toHaveLength(3)

    const allIds = logos.flatMap((logo) => [
      ...gradientIds(logo),
      ...[...logo.querySelectorAll('clipPath')].map((clip) => clip.id),
    ])
    expect(allIds).toHaveLength(9)
    expect(new Set(allIds).size).toBe(allIds.length)
    for (const id of allIds) {
      expect(id).toMatch(/^[a-zA-Z][\w-]*$/)
    }

    for (const logo of logos) {
      const ownIds = new Set([...logo.querySelectorAll('[id]')].map((node) => node.id))
      const refs = referencedIds(logo)
      expect(refs.length).toBeGreaterThan(0)
      for (const ref of refs) {
        expect(ownIds.has(ref)).toBe(true)
      }
    }
  })

  it('is hidden from assistive tech by default', () => {
    render(<BrandLogo />)
    const logo = screen.getByTestId('brand-logo')

    expect(logo).toHaveAttribute('aria-hidden', 'true')
    expect(logo).not.toHaveAttribute('role')
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
  })

  it('exposes an accessible name when used standalone', () => {
    render(<BrandLogo decorative={false} />)
    const logo = screen.getByRole('img', { name: BRAND_LOGO_LABEL })

    expect(logo).not.toHaveAttribute('aria-hidden')
  })

  it('forwards className for layout styling', () => {
    render(<BrandLogo className="shrink-0 rounded-[23%]" />)

    expect(screen.getByTestId('brand-logo')).toHaveClass('shrink-0', 'rounded-[23%]')
  })
})
