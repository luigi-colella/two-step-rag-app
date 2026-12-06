import Box from '@cloudscape-design/components/box'
import HelpPanel from '@cloudscape-design/components/help-panel'

/** What the Documents page does and how to update a Document (ADR-0011). */
export function DocumentsHelp() {
  return (
    <HelpPanel header={<h2>Documents</h2>}>
      <p>
        The Library holds every document you upload. Each question searches all of its indexed documents and the answer
        cites the passages it used.
      </p>
      <h3>Supported files</h3>
      <p>
        Markdown files (<code>.md</code> or <code>.markdown</code>), UTF-8 encoded, up to 5 MB. Headings, paragraphs,
        block quotes and simple lists are supported. A file with code blocks, tables, HTML or other Markdown that is not
        supported yet is rejected, and the message names each element and its lines.
      </p>
      <h3>Scripts</h3>
      <p>
        <code>{'<script>'}</code> elements are removed before a file is stored, after you confirm. A file waits for
        your confirmation for one hour at most.
      </p>
      <h3>Statuses</h3>
      <dl>
        <dt>Pending</dt>
        <dd>Waiting to be indexed.</dd>
        <dt>Processing</dt>
        <dd>Being split into passages and indexed.</dd>
        <dt>Indexed</dt>
        <dd>Searched by every question.</dd>
        <dt>Failed</dt>
        <dd>Not indexed, for the reason shown. Use Retry, or Retry all failed.</dd>
      </dl>
      <p>A document that stays pending or processing for too long can be retried too.</p>
      <h3>Updating a document</h3>
      <p>
        Documents have no versions. To update one, use <Box variant="strong">Replace</Box>: the current document is
        deleted and the new file is indexed in its place. Answers that cited the old document show it as a deleted
        document.
      </p>
      <p>
        A file with the same name as a document asks whether to replace that document or keep both. A file with the
        same content as a document is rejected as a duplicate.
      </p>
      <h3>Deleting a document</h3>
      <p>
        Deleting removes the document, its passages and the excerpts quoted by past answers. The answers stay; their
        citations of it show &quot;Deleted document&quot;.
      </p>
    </HelpPanel>
  )
}
