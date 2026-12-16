# Rolda Copilot

Prueba de concepto de un agente de IA para quien gestiona un equipo: preguntas por fichajes, horas y ausencias, y solo afirma lo que respaldan los datos.

**Ejemplo:** preguntas «¿quién no cerró el martes 3?» y responde «Ana», porque lo ha consultado en los datos.

## Qué incluye la PoC

1. Una empresa ficticia con anomalías y sus respuestas correctas.
2. Un agente que se usa desde la terminal, con herramientas de solo lectura.
3. Una evaluación que compara modelos por aciertos, coste y tiempo de respuesta.

No incluye web, usuarios ni base de datos, ni se conecta a ningún sistema real.

## Reglas

- **Nunca datos reales**: ni de clientes ni propios. Solo la empresa ficticia.
- **Los números los calcula el código**, no el modelo.
- **El modelo no recibe nombres de los datos**: las herramientas devuelven códigos («E1») y el programa pone el nombre al mostrar la respuesta.
- **El agente depende de una interfaz de herramientas**, no de dónde salen los datos.
- **La clave de la API va en `.env`**, que no se sube al repositorio.

El trabajo está en las [issues](../../issues): una PR por issue, con tests y CI.
