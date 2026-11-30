import { Link } from 'react-router-dom'
import { EmptyState } from '../components/ui'

export default function NotFound() {
  return (
    <EmptyState title="Page not found">
      <Link to="/" className="text-accent underline">
        Back to the Monday screen
      </Link>
    </EmptyState>
  )
}
