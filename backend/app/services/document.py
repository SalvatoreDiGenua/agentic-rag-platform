from ..models.document import Document


class DocumentService:
    def process_document(self, document: Document) -> Document:
        return Document(
            content=document.content,
            name=document.name,
            uploaded_at=document.uploaded_at,
        )
