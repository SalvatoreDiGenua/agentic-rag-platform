from pypdf import PdfReader
from io import BytesIO


class PdfExtractor:
    def extract(self, content: bytes) -> str:
        stream = BytesIO(content)
        reader = PdfReader(stream=stream)
        texts: list[str] = []
        for page in reader.pages:
            text_extracted = page.extract_text()
            texts.append(text_extracted)

        return "\n--- NEW PAGE ---\n".join(texts)
