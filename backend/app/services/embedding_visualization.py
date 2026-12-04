# La proiezione bidimensionale mostra come la domanda e i passaggi recuperati si
# collocano rispetto al corpus.

import uuid
from pathlib import Path

import numpy as np
from adjustText import adjust_text
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from sklearn.decomposition import PCA

from ..models.document import DocumentRetrievedChunks, DocumentVectors


class EmbeddingVisualizationService:
    def create_matrix(
        self,
        document_vectors: DocumentVectors,
    ) -> np.ndarray:
        return self._project([item.vector for item in document_vectors])

    def create_matrix_with_query(
        self,
        document_vectors: DocumentVectors,
        query_embedding: list[float],
    ) -> np.ndarray:
        vectors = [item.vector for item in document_vectors]
        vectors.append(query_embedding)
        return self._project(vectors)

    @staticmethod
    def _project(vectors: list[list[float]]) -> np.ndarray:
        if len(vectors) < 2:
            return np.zeros((len(vectors), 2))
        matrix = np.asarray(vectors)
        if matrix.shape[1] == 1:
            values = matrix[:, 0]
            return np.column_stack((values - values.mean(), np.zeros(len(values))))
        return PCA(n_components=2).fit_transform(matrix)

    def plot(
        self,
        coordinates: np.ndarray,
        document_vectors: DocumentVectors,
        retrieved_chunks: DocumentRetrievedChunks,
    ) -> Path:
        retrieved_chunks_by_id = {chunk.chunk_id: chunk for chunk in retrieved_chunks}

        document_coordinates = coordinates[:-1]
        query_coordinate = coordinates[-1]

        fig = Figure(figsize=(12, 8))
        FigureCanvasAgg(fig)
        ax = fig.subplots()

        # Tutti i chunk
        ax.scatter(  # type: ignore
            document_coordinates[:, 0],
            document_coordinates[:, 1],
            s=25,
            alpha=0.18,
            label="All chunks",
            zorder=1,
        )

        retrieved_label_added = False
        texts = []

        for coordinate, document_vector in zip(
            document_coordinates,
            document_vectors,
        ):
            retrieved_chunk = retrieved_chunks_by_id.get(document_vector.chunk_id)

            if retrieved_chunk is None:
                continue

            # Collegamento Query -> chunk
            ax.plot(  # type: ignore
                [query_coordinate[0], coordinate[0]],
                [query_coordinate[1], coordinate[1]],
                linestyle="--",
                linewidth=0.8,
                alpha=0.20,
                zorder=2,
            )

            # Chunk recuperato
            ax.scatter(  # type: ignore
                coordinate[0],
                coordinate[1],
                marker="^",
                s=120,
                edgecolors="black",
                linewidths=0.8,
                label=("Retrieved chunks" if not retrieved_label_added else None),
                zorder=3,
            )

            retrieved_label_added = True

            label = (
                f"p.{document_vector.page_number} · "
                f"chunk {document_vector.chunk_index}\n"
                f"similarity {retrieved_chunk.score:.3f}"
            )

            text = ax.annotate(  # type: ignore
                label,
                (coordinate[0], coordinate[1]),
                fontsize=9,
                zorder=4,
            )

            texts.append(text)  # type: ignore

        # Query
        ax.scatter(  # type: ignore
            query_coordinate[0],
            query_coordinate[1],
            marker="*",
            s=350,
            edgecolors="black",
            linewidths=1,
            label="Query",
            zorder=5,
        )

        query_text = ax.annotate(  # type: ignore
            "Query",
            (query_coordinate[0], query_coordinate[1]),
            fontsize=10,
            fontweight="bold",
            zorder=6,
        )

        texts.append(query_text)  # type: ignore

        # Evita la sovrapposizione delle label
        adjust_text(
            texts,
            ax=ax,
            expand=(1.2, 1.4),
            force_text=(0.5, 0.8),
            force_static=(0.5, 0.8),
            force_pull=(0.3, 0.3),
            arrowprops={
                "arrowstyle": "-",
                "alpha": 0.35,
                "linewidth": 0.8,
            },
        )

        # Titolo
        ax.set_title(  # type: ignore
            "RAG retrieval",
            fontsize=18,
            fontweight="bold",
            pad=20,
        )

        ax.text(  # type: ignore
            0.5,
            1.01,
            "Document chunks and query embedding projected with PCA",
            transform=ax.transAxes,
            ha="center",
            fontsize=10,
        )

        ax.set_xlabel("Principal Component 1")  # type: ignore
        ax.set_ylabel("Principal Component 2")  # type: ignore

        ax.grid(  # type: ignore
            alpha=0.15,
            linewidth=0.8,
        )

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

        ax.legend(  # type: ignore
            frameon=False,
            loc="best",
        )

        ax.margins(0.15)

        fig.tight_layout()

        output_directory = Path("generated/visualizations")
        output_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        output_path = output_directory / f"embedding_visualization_{uuid.uuid4()}.png"

        fig.savefig(  # type: ignore
            output_path,
            dpi=150,
            bbox_inches="tight",
        )

        return output_path
