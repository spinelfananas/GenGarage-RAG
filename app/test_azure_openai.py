#
# Autor: Carlos Galán
# Fecha: 25/11/26
#

from azure_openai_client import ask_model

# Pregunta de prueba 
question = """
Estoy realizando un POC llamado GenGarage RAG.
Explica en 3 frases qué es un modelo de inteligencia artificial generativa.
"""

# Enviar pregunta a Azure OpenAI
print("Enviando pregunta a Azure OpeAI...")

answer = ask_model(question)

print("\nRESPUESTA DEL MODELO:")
print(answer)
