import os
import chromadb
from sentence_transformers import SentenceTransformer
from anthropic import Anthropic
from pathlib import Path
import json

BASE_DIR = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent))
VECTOR_DIR = BASE_DIR / "Web_App/vectorstore"

class RAGEngine:
    def __init__(self):
        VECTOR_DIR.mkdir(parents=True, exist_ok=True)
        self.chroma_client = chromadb.PersistentClient(path=str(VECTOR_DIR))
        # This will download the model on first init (~80MB)
        self.model = SentenceTransformer('all-MiniLM-L6-v2')
        self.anthropic = Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
        self.collection = self.chroma_client.get_or_create_collection(name="project_earth_vault")

    def chunk_text(self, text, chunk_size=1500):
        """Split text into chunks with overlap."""
        chunks = []
        start = 0
        while start < len(text):
            end = start + chunk_size
            chunks.append(text[start:end])
            start += chunk_size - 300 # 300 char overlap
        return chunks

    def index_note(self, filename, content, metadata):
        """Chunk and index a note."""
        # Remove frontmatter for indexing
        import re
        clean_content = re.sub(r'^---.*?---', '', content, flags=re.DOTALL).strip()
        
        chunks = self.chunk_text(clean_content)
        ids = [f"{filename}_{i}" for i in range(len(chunks))]
        
        # Ensure metadata values are strings/ints/floats for Chroma
        clean_metadata = {}
        for k, v in metadata.items():
            if isinstance(v, (str, int, float, bool)):
                clean_metadata[k] = v
            else:
                clean_metadata[k] = str(v)
        
        metadatas = [clean_metadata for _ in chunks]
        embeddings = self.model.encode(chunks).tolist()
        
        self.collection.upsert(
            ids=ids,
            embeddings=embeddings,
            metadatas=metadatas,
            documents=chunks
        )

    def query_vault(self, question):
        """Retrieve relevant chunks and synthesize answer with Claude."""
        # 1. Embed question
        query_embeddings = self.model.encode([question]).tolist()
        
        # 2. Retrieve top-k chunks
        results = self.collection.query(
            query_embeddings=query_embeddings,
            n_results=7
        )
        
        docs = results['documents'][0]
        meta = results['metadatas'][0]
        
        # 3. Format context
        context_blocks = []
        for doc, m in zip(docs, meta):
            speaker = m.get('speaker', 'Unknown')
            title = m.get('title', 'Unknown Note')
            context_blocks.append(f"Source: {title} | Speaker: {speaker}\nContent: {doc}")
            
        context_text = "\n\n---\n\n".join(context_blocks)
        
        # 4. Synthesize with Claude
        system_prompt = "You are the Project Earth Intelligence System. You have access to high-density interview transcripts. Your goal is to synthesize answers from the provided context. Always cite the speaker and note title. If you don't know the answer based on the context, say so."
        
        prompt = f"Context from Intelligence Vault:\n{context_text}\n\nUser Question: {question}"

        response = self.anthropic.messages.create(
            model="claude-3-5-sonnet-20241022",
            max_tokens=1024,
            system=system_prompt,
            messages=[{"role": "user", "content": prompt}]
        )
        
        return {
            "answer": response.content[0].text,
            "sources": meta,
            "chunks": docs
        }

# Singleton instance
engine = None

def get_engine():
    global engine
    if engine is None:
        engine = RAGEngine()
    return engine
