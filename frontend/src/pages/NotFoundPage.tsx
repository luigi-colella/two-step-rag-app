import Box from '@cloudscape-design/components/box'
import ContentLayout from '@cloudscape-design/components/content-layout'
import Header from '@cloudscape-design/components/header'
import Link from '@cloudscape-design/components/link'
import { useNavigate } from 'react-router'
import { Shell } from '../layout/Shell.tsx'

export function NotFoundPage() {
  const navigate = useNavigate()
  return (
    <Shell>
      <ContentLayout header={<Header variant="h1">Page not found</Header>}>
        <Box variant="p">
          This page does not exist.{' '}
          <Link
            href="/documents"
            onFollow={(event) => {
              event.preventDefault()
              void navigate('/documents')
            }}
          >
            Go to Documents
          </Link>
        </Box>
      </ContentLayout>
    </Shell>
  )
}
