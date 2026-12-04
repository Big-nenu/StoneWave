"""Synthetic research corpus. Root/branch/expected IDs are evaluation labels only."""
def make(groups):
    rows=[]
    for root,branches in groups.items():
        for branch,texts in branches.items():
            for k,text in enumerate(texts,1):
                rows.append({"id":f"{root}.{branch}.{k}","root":root,"branch":branch,"text":text})
    return rows

CAL=make({
"Granito":{
"almacen":["Granito guarda perfiles en SQLite.","Granito ejecuta copias de seguridad de SQLite.","Granito restaura registros desde un archivo BAK."],
"cliente":["Granito tiene una interfaz Flutter.","Granito muestra notificaciones en Flutter.","Granito permite cambiar el color de la pantalla."],
"control":["Granito verifica permisos antes de ejecutar comandos.","Granito registra acciones autorizadas.","Granito bloquea comandos destructivos."]},
"Marfil":{
"almacen":["Marfil guarda conversaciones en SQLite.","Marfil recupera el historial de SQLite.","Marfil realiza respaldos nocturnos de la base."],
"cliente":["Marfil utiliza Flutter para el chat.","Marfil renderiza mensajes Markdown en Flutter.","Marfil tiene un selector de tema visual."],
"modelo":["Marfil usa Gemma para generar respuestas.","Marfil cambia el modelo Gemma sin reiniciar.","Marfil mide la latencia de inferencia."]}
})
TEST=make({
"Cobalto":{
"recuperacion":["Cobalto utiliza EmbeddingGemma para obtener vectores de 768 dimensiones.","Cobalto compara vectores normalizados mediante coseno.","Cobalto combina BM25 con EmbeddingGemma para recuperar recuerdos.","Cobalto mide la latencia de busqueda semantica."],
"persistencia":["Cobalto conserva los recuerdos en SQLite.","Cobalto guarda las versiones retiradas en SQLite.","Cobalto debe borrar las citas al eliminar su mensaje original.","Cobalto hace copias de seguridad de la base cada domingo."],
"consolidacion":["Cobalto analiza contradicciones durante el dreaming.","Cobalto genera hipotesis con referencias a sus fuentes.","Cobalto relaciona recuerdos durante el dreaming nocturno.","Cobalto invalida conclusiones cuando cambia una evidencia."]},
"Arce":{
"permisos":["Arce solicita permiso antes de editar archivos.","Arce conserva el registro de permisos en SQLite.","Arce verifica la autorizacion antes de ejecutar PowerShell.","Arce permite cancelar una accion antes de escribir."],
"recuperacion":["Arce interpreta errores de PowerShell.","Arce ejecuta una prueba de compilacion despues de corregir el fallo.","Arce selecciona una accion de recuperacion con un modelo local.","Arce muestra el codigo de salida de cada comando."],
"integracion":["Arce conecta herramientas mediante MCP.","Arce usa MCP para consultar una memoria externa.","Arce limita los resultados MCP a un presupuesto de contexto.","Arce registra nombres y argumentos de herramientas ejecutadas."]},
"Opalo":{
"interfaz":["Opalo usa Flutter para la interfaz movil.","Opalo renderiza Markdown y negritas con Flutter.","Opalo tiene un selector de modelo en el chat.","Opalo permite cambiar el color de la interfaz."],
"persistencia":["Opalo almacena conversaciones en SQLite.","Opalo sincroniza el historial mediante HTTPS.","Opalo recupera mensajes originales al abrir la aplicacion.","Opalo exporta conversaciones para hacer un respaldo."],
"inferencia":["Opalo ejecuta Gemma sin conexion a internet.","Opalo utiliza un modelo local para responder mensajes.","Opalo mide la latencia de inferencia en el telefono.","Opalo permite descargar el modelo antes de iniciar el chat."]},
"Junco":{
"hardware":["Junco controla un servomotor mediante ESP32.","Junco usa un sensor de temperatura con ESP32.","Junco necesita un regulador de cinco voltios.","Junco se alimenta con una bateria recargable."],
"vision":["Junco envia fotogramas de la camara al modelo visual.","Junco detecta obstaculos mediante imagenes.","Junco ajusta la resolucion de la camara.","Junco utiliza un modelo local para reconocer objetos."],
"integracion":["Junco recibe comandos HTTP desde el agente.","Junco conecta herramientas mediante MCP.","Junco devuelve el estado del servo por HTTP.","Junco permite consultar sensores con herramientas MCP."]}
})
QUERIES=[
("Cobalto: cuantos componentes tiene el vector?",["Cobalto.recuperacion.1"]),
("Como compara la similitud de recuerdos Cobalto?",["Cobalto.recuperacion.2"]),
("Cuando se hace el respaldo de Cobalto?",["Cobalto.persistencia.4"]),
("Que ocurre con las citas de Cobalto si borramos su fuente?",["Cobalto.persistencia.3"]),
("Como crea Cobalto deducciones con evidencia?",["Cobalto.consolidacion.2"]),
("Que hace Cobalto si una fuente cambia?",["Cobalto.consolidacion.4"]),
("Arce: autorizacion antes de modificar documentos",["Arce.permisos.1"]),
("En que base guarda Arce las autorizaciones?",["Arce.permisos.2"]),
("Que shell utiliza Arce para diagnosticar fallas?",["Arce.recuperacion.1"]),
("Arce prueba la compilacion tras arreglar errores?",["Arce.recuperacion.2"]),
("Arce: como consulta una memoria ajena?",["Arce.integracion.2"]),
("Como limita Arce el tamano de las respuestas de herramientas?",["Arce.integracion.3"]),
("Que tecnologia usa Opalo para su aplicacion movil?",["Opalo.interfaz.1"]),
("Opalo: problema con texto enriquecido en el chat",["Opalo.interfaz.2"]),
("Como transmite Opalo el historial entre equipos?",["Opalo.persistencia.2"]),
("Opalo: recuperar mensajes al reabrir el programa",["Opalo.persistencia.3"]),
("Opalo responde sin internet con que modelo?",["Opalo.inferencia.1"]),
("Opalo mide velocidad del modelo en el telefono?",["Opalo.inferencia.3"]),
("Cuanto voltaje necesita el regulador de Junco?",["Junco.hardware.3"]),
("Que alimenta el robot Junco?",["Junco.hardware.4"]),
("Junco envia imagenes a que tipo de modelo?",["Junco.vision.1"]),
("Como cambia Junco la calidad de imagen de su camara?",["Junco.vision.3"]),
("Junco: como recibe ordenes del agente?",["Junco.integracion.1"]),
("Junco: protocolo para consultar estado del motor",["Junco.integracion.3"]),
("Que proyectos conectan herramientas mediante MCP?",["Arce.integracion.1","Junco.integracion.2"]),
("Que proyectos usan SQLite para recuerdos y conversaciones?",["Cobalto.persistencia.1","Opalo.persistencia.1"]),
("Compara la memoria de Cobalto y el registro de autorizaciones de Arce",["Cobalto.persistencia.1","Arce.permisos.2"]),
("Opalo y Junco: modelos locales para chat y reconocimiento de objetos",["Opalo.inferencia.2","Junco.vision.4"]),
("Que proyectos miden latencia de busqueda o inferencia?",["Cobalto.recuperacion.4","Opalo.inferencia.3"]),
("Cual usa SQLite para guardar versiones y cual guarda permisos?",["Cobalto.persistencia.2","Arce.permisos.2"]),
("Cuantos gigabytes de VRAM tiene Junco?",[]),
("Cual es el correo del responsable de Arce?",[]),
("Que licencia tiene Cobalto?",[]),
("Cuanto cuesta comprar Opalo?",[])
]
