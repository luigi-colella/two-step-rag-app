import ContentLayout from '@cloudscape-design/components/content-layout'
import Header from '@cloudscape-design/components/header'

export default function App() {
  return (
    <ContentLayout
      header={
        <Header variant="h1" description="Ask questions about your Markdown documents.">
          two-step-rag-app
        </Header>
      }
    />
  )
}
