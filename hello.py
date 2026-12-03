from google import genai

client = genai.Client()

response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents="A shop sells pens at 3 for $2. How much do 20 pens cost if you must buy in packs of 3? Explain.",
)

print(response.text)
print(response.usage_metadata)