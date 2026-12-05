import type { ReactNode } from 'react'

export function PageHeader({
  title,
  trail,
  extra,
}: {
  title: string
  trail: string
  extra?: ReactNode
}) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        <p className="crumb">{trail}</p>
      </div>
      {extra ? <div className="page-header-extra">{extra}</div> : null}
    </header>
  )
}
