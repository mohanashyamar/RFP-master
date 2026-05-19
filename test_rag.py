import sys
from pathlib import Path
import asyncio

sys.path.insert(0, "src")

from local_rag import vectorstore, reranker, llm
from local_rag.retrieval import execute_retrieval
from local_rag.formatters import compile_xml_context

async def main():
    print("Loading vector store and reranker models...")
    vectorstore.load()
    reranker.preload()
    
    question = "How long are proxy logs kept?"
    print(f"\n[1] Question: {question}")
    
    print("\n[2] Executing Retrieval (Hybrid Search + Reranking)...")
    outcome = execute_retrieval(query=question, max_results=3)
    
    print(f"\nRetrieval Status: {outcome.status}")
    print(f"Time taken: {outcome.metadata.total_ms:.2f} ms")
    
    if not outcome.results:
        print("No results found.")
        return
        
    print("\n[3] Top Retrieved Chunks:")
    for idx, r in enumerate(outcome.results):
        print(f"--- Result {idx+1} ---")
        print(f"Source: {r.source}")
        print(f"Vector Score: {r.vector_score:.4f} | Rerank Score: {r.rerank_score:.4f}")
        print(f"Text Snippet: {r.document[:250]}...")
        
    print("\n[4] Generating LLM Answer from context...")
    context = compile_xml_context(outcome.results)
    
    # We will pass the context. Depending on whether LLM uses TIR cloud or local provider.
    try:
        answer = await llm.generate_async(question, context)
        print(f"\nFinal Answer:\n{answer}")
    except Exception as e:
        print(f"\nLLM Error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
