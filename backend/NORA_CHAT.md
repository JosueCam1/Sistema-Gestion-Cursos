# Nora conversacional

El estudiante puede abrir **WhatsApp → Pregúntale a Nora** en el portal.
Puede preguntar «¿Qué tareas vencen mañana?» o «Explícame la planificación
de proyectos». Las fechas se consultan en la base, en hora de Ecuador. Las
explicaciones se basan en texto publicado de temas, materiales y actividades de
los cursos matriculados. Los borradores, cursos de otra persona y contenidos de
temas ocultos no se usan. Nora indica sus fuentes y no lee adjuntos PDF en esta
versión. Si no encuentra texto pertinente o el modelo no responde, da una
respuesta explícita o muestra fragmentos; no afirma haber generado una respuesta.

El backend no guarda el historial de preguntas. La vista conserva el historial
solo mientras está abierta. Desde un tema, utiliza ese contexto si es
accesible; soltar el contexto permite buscar entre todos los cursos. No se
envían calificaciones, correos ni matrículas al modelo. No habilita herramientas
en el modelo ni permite cambios en el portal a través de preguntas.

## Modelo local

Puedes conectar un modelo compatible con [Ollama Chat](https://docs.ollama.com/api/chat)
con `NORA_OLLAMA_MODEL` y `NORA_OLLAMA_PORT` (por defecto 11434), o iniciar el
servicio local de demostración `backend/nora_runtime/server.mjs` con Node,
sus dependencias y un archivo GGUF autorizado. La demo usa un Qwen2.5 local
desde el puerto 11445. La comunicación con el modelo es únicamente por
127.0.0.1. Este modo no requiere cuenta ni API de IA externa. Se debe valorar
la calidad con el material real y revisar respuestas antes de usarlo en clase.

## WhatsApp

La misma función atiende preguntas por texto en el webhook firmado después de
vincular y verificar el número registrado. El canal se activa explícitamente
con `NORA_WHATSAPP_CHAT_ENABLED=true` en una instancia aprobada y configurada con
Meta. Las respuestas indican el título de la fuente; los comandos y la baja
siguen funcionando. El webhook tiene una prueba con Meta simulada. Para probar
el chat real, primero configura un número de prueba de WhatsApp Business,
un webhook HTTPS y una cuenta de prueba. No autorices alumnos reales ni actives
envíos en una demo. Nora es ayuda del aula, no una IA general en WhatsApp.

## Consultas con el modelo local

Activa `NORA_TOOL_MODE=true` para que el modelo elija consultas de solo lectura
a tareas, clases, notas, cursos y avisos. La API valida el código de consulta y solo
lee información de la cuenta, de cursos inscritos y material publicado. No se ejecutan
comandos ni consultas SQL escritos por el modelo. El navegador conserva la última
pregunta mientras el chat esté abierto; no se guarda historial en la base. El modelo
que ya usa la demo sirve también para clasificar, sin descargar otro.
