#
# Autor: Carlos Galán
# Fecha: 25/11/26
#

if __package__:
    from .azure_search_client import search_hybrid
    from .azure_openai_client import ask_model_with_context
else:
    from azure_search_client import search_hybrid
    from azure_openai_client import ask_model_with_context


question = "¿De acuerdo con que Ley de contratos del sector público, en el marco de esta consulta segarantizará la no restricción de la competencia y el cumplimiento de los principios generales de transparencia y publicidad, y de igualdad de trato y no discriminación, sin perjuicio de las garantías de confidencialidad.?"


print("\nFASE 1: Buscando información en Azure AI Search...\n")

try:
    documents = search_hybrid(question, top=5, source_format="pdf")

    print(f"Fragmentos recuperados: {len(documents)}")

    if not documents:
        print("No se ha encontrado información.")
    else:

        print("\nFASE 2: Enviando contexto a GPT-4.1-mini...\n")

        answer = ask_model_with_context(
            question=question,
            documents=documents
        )

        print("\n========== RESPUESTA RAG ==========\n")
        print(answer)

        print("\n========== FUENTES RECUPERADAS ==========\n")

        for i, document in enumerate(documents, start=1):
            print(f"{i}. {document['title']}")
            print(f"   Identificador: {document['parent_id']}")

except Exception as e:
    print("\nERROR DURANTE LA PRUEBA RAG:")
    print(type(e).__name__, str(e))
    raise