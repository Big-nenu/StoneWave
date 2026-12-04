"""New synthetic corpus. Expected topic/ref labels are evaluation only."""
ROWS={
"tamarindo":[
"Tamarindo es una memoria de largo plazo que utiliza SQLite.",
"Tamarindo almacena citas originales con referencias a mensajes.",
"Tamarindo limita las consultas a 900 caracteres.",
"Tamarindo ejecuta respaldos cada jueves.",
"Tamarindo usa Python para reconstruir el indice de embeddings.",
"Tamarindo analiza contradicciones durante el dreaming.",
"Tamarindo conserva el historial de correcciones.",
"Tamarindo expone consultas de memoria mediante MCP.",
"Tamarindo no envia recuerdos fuera del dispositivo.",
"Tamarindo utiliza EmbeddingGemma para buscar recuerdos."],
"albatros":[
"Albatros es un agente CLI para editar repositorios y ejecutar comandos.",
"Albatros utiliza SQLite para registrar permisos.",
"Albatros limita la salida de comandos a 5000 caracteres.",
"Albatros ejecuta respaldos cada sabado.",
"Albatros usa Python para validar argumentos de herramientas.",
"Albatros solicita permiso antes de borrar archivos.",
"Albatros recupera fallos de compilacion mediante acciones correctivas.",
"Albatros conecta herramientas mediante MCP.",
"Albatros muestra la ruta antes de editar un archivo.",
"Albatros utiliza Nemotron para generar planes de ejecucion."],
"azucena":[
"Azucena es una aplicacion movil de chat con Flutter.",
"Azucena utiliza SQLite para almacenar conversaciones.",
"Azucena limita cada respuesta a 1800 caracteres.",
"Azucena ejecuta respaldos cada lunes.",
"Azucena usa Gemma para responder sin conexion.",
"Azucena sincroniza conversaciones mediante HTTPS.",
"Azucena muestra texto Markdown en la pantalla.",
"Azucena conecta herramientas mediante MCP.",
"Azucena tiene un selector de tema visual.",
"Azucena descarga el modelo antes de iniciar el chat."],
"ciclamen":[
"Ciclamen es un robot con una placa ESP32 y un servomotor.",
"Ciclamen utiliza SQLite para almacenar mediciones.",
"Ciclamen toma una lectura cada 45 segundos.",
"Ciclamen ejecuta respaldos cada martes.",
"Ciclamen utiliza Python para procesar las imagenes de su camara.",
"Ciclamen necesita un regulador de cinco voltios.",
"Ciclamen mide temperatura mediante TMP117.",
"Ciclamen conecta sensores mediante MCP.",
"Ciclamen recibe comandos de movimiento por HTTP.",
"Ciclamen usa Gemma para describir imagenes."]
}
# Each event: expected focus (tuple), question, supporting source IDs, category.
# Some messages intentionally ambiguous or outside the known topics.
SESSIONS=[
[
(("tamarindo",),"Que base utiliza Tamarindo?",["tamarindo.1"],"named"),
(("tamarindo",),"Y cada cuando se hace el respaldo?",["tamarindo.4"],"implicit"),
(("tamarindo",),"Cual es el limite de caracteres?",["tamarindo.3"],"implicit"),
(("albatros",),"Ahora quiero saber que hace el agente de terminal cuando falla la compilacion.",["albatros.7"],"switch"),
(("albatros",),"Que limite tiene el texto que devuelve?",["albatros.3"],"implicit"),
(("albatros",),"Y antes de editar, que me muestra?",["albatros.9"],"implicit"),
((),"Quiero preparar arroz para comer, recuerdas mi receta?",[],"outside")
],
[
(("azucena",),"Azucena: que tecnologia tiene la interfaz?",["azucena.1"],"named"),
(("azucena",),"Que dia hace el respaldo?",["azucena.4"],"implicit"),
(("ciclamen",),"Que voltaje necesita el regulador del robot?",["ciclamen.6"],"switch"),
(("ciclamen",),"Y que sensor mide la temperatura?",["ciclamen.7"],"implicit"),
(("ciclamen",),"Que guarda en SQLite?",["ciclamen.2"],"implicit"),
((),"No se a cual de nuestros proyectos aplicar SQLite, cual tenia el limite de caracteres?",[],"ambiguous"),
(("azucena",),"Regresando a Azucena, como sincroniza los chats?",["azucena.6"],"named")
],
[
((),"Cual es el dia del respaldo?",[],"ambiguous"),
(("albatros",),"De Albatros, que modelo planea acciones?",["albatros.10"],"named"),
(("albatros",),"Que guarda en la base?",["albatros.2"],"implicit"),
(("tamarindo",),"Ahora me interesa la memoria, como conserva el historial al corregir recuerdos?",["tamarindo.7"],"switch"),
(("tamarindo",),"Y salen los recuerdos a internet?",["tamarindo.9"],"implicit"),
(("tamarindo","albatros"),"Compara los dias de respaldo de Tamarindo y Albatros.",["tamarindo.4","albatros.4"],"cross"),
((),"Cual es mi numero de cliente de internet?",[],"outside")
],
[
(("ciclamen",),"Ciclamen, como recibe ordenes de movimiento?",["ciclamen.9"],"named"),
(("ciclamen",),"Cada cuanto toma una lectura?",["ciclamen.3"],"implicit"),
(("azucena",),"Quiero saber con que modelo responde el chat movil sin internet.",["azucena.5"],"switch"),
(("azucena",),"Cual es el limite de caracteres?",["azucena.3"],"implicit"),
(("azucena","ciclamen"),"Azucena y Ciclamen usan Gemma para lo mismo?",["azucena.5","ciclamen.10"],"cross"),
(("azucena",),"Cuantos usuarios activos tiene Azucena?",[],"unknown"),
((),"Que pelicula vimos el fin de semana?",[],"outside")
]
]
