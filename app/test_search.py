#
# Autor: Carlos Galán
# Fecha: 25/11/26
#

if __package__:
    from .azure_search_client import search_hybrid
else:
    from azure_search_client import search_hybrid


question = "¿Cual es el objetivo de la consulta preliminar de mercado para la ya aplicada a la contratación pública CPM-2026-1?"

print("\nConsultando Azure AI Search...")

try:
    results = search_hybrid(question, top=5, source_format="pdf")
    print(f"Resultados encontrados: {len(results)}")

    for i, document in enumerate(results, start=1):
        print(f"--- Resultado {i} ---")
        print("Título:", document["title"])
        print("Fragmento:", document["chunk"][:500])
        print("Puntuación:", document["score"])
        print()

except Exception as e:
    print("Error al consultar Azure AI Search:")
    print(type(e).__name__, str(e))
    raise