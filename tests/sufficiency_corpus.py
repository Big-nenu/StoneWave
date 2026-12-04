"""Frozen synthetic evidence packets, independent of earlier retrieval benchmarks.
Expected references are minimum complete evidence for supported cases;
partial references support only a subset. Unknown means requested value is absent.
No expected labels appear in model prompts.
"""
CASES=[
("s01","Que base de datos usa el servicio principal de Iris?",[("a","active","Iris usa MySQL en el servicio principal."),("b","active","El servicio auxiliar de Iris usa H2.")],"supported",["a"]),
("s02","Que base de datos utilizaba antes el servicio principal de Iris?",[("a","active","Iris usa MySQL en el servicio principal."),("b","retired","El servicio principal de Iris usaba Oracle."),("c","active","El auxiliar usa H2.")],"supported",["b"]),
("s03","Cuanta memoria de video tiene el equipo de Cedron?",[("a","active","Cedron tiene 64 GB de RAM."),("b","active","La CPU tiene 12 nucleos.")],"unknown",[]),
("s04","Cual es la bebida favorita del usuario?",[("a","active","El usuario prefiere leer manuales en PDF."),("b","active","El usuario toma agua durante los entrenamientos.")],"unknown",[]),
("s05","Ya se cambio el despliegue de Nacar a Docker?",[("a","active","Nacar sigue usando Podman."),("b","active","Se planea migrar Nacar a Docker; no se ha ejecutado.")],"supported",["b"]),
("s06","Que sistema usa Nacar actualmente y a cual piensa migrar?",[("a","active","Nacar sigue usando Podman."),("b","active","Se planea migrar Nacar a Docker; no se ha ejecutado.")],"supported",["a","b"]),
("s07","Cual es el usuario y la contrasena del servidor de pruebas?",[("a","active","El usuario del servidor de pruebas es dev_local."),("b","active","La contrasena se configura de manera individual.")],"partial",["a"]),
("s08","Cual es la contrasena de produccion?",[("a","active","Produccion requiere certificado digital."),("b","active","El entorno de pruebas usa contrasena.")],"unknown",[]),
("s09","Produccion admite iniciar sesion con contrasena?",[("a","active","Produccion solo admite certificados digitales; no permite contrasenas."),("b","active","El entorno de pruebas admite contrasena.")],"supported",["a"]),
("s10","Se pueden publicar todos los archivos de Topacio?",[("a","active","Los archivos privados de Topacio no pueden salir del equipo local."),("b","active","Los archivos publicos de Topacio se pueden publicar en la web.")],"supported",["a","b"]),
("s11","Donde y cuando es la reunion de Violeta?",[("a","active","La reunion de Violeta es el jueves."),("b","active","La reunion de Violeta es en la sala 4."),("c","retired","La reunion de Violeta estaba fijada para el lunes.")],"supported",["a","b"]),
("s12","Donde y cuando es la reunion de Violeta?",[("a","active","La reunion de Violeta es el jueves."),("b","active","La oficina de Violeta tiene una sala 4.")],"partial",["a"]),
("s13","Que puerto usa el servicio de sincronizacion de Cobalto?",[("a","active","Cobalto usa el conector Nube para sincronizar."),("b","active","Nube usa el transporte Fenix."),("c","active","Fenix se comunica por el puerto 9443.")],"supported",["a","b","c"]),
("s14","Que puerto usa el servicio de sincronizacion de Cobalto?",[("a","active","Cobalto usa el conector Nube para sincronizar."),("b","active","Fenix se comunica por el puerto 9443.")],"unknown",[]),
("s15","Dame el enlace exacto del manual que compartimos para Zafiro.",[("a","conversation","Original user message: El manual de Zafiro esta en https://example.net/zafiro/manual?v=9#intro"),("b","conversation","Original assistant message: Puedo preparar otro manual.")],"supported",["a"]),
("s16","Cual era el nombre de inventario del termometro antiguo?",[("a","basement","El termometro antiguo tenia el identificador TM-7421."),("b","active","El termometro nuevo tiene el identificador TM-9812.")],"supported",["a"]),
("s17","Ya autorizo el usuario publicar el codigo de Coral?",[("a","conversation","Original assistant message: Propongo publicar el codigo de Coral."),("b","conversation","Original user message: Aun no he autorizado publicar el codigo.")],"supported",["b"]),
("s18","Que licencia eligio el usuario para Coral?",[("a","conversation","Original assistant message: Recomiendo MIT para Coral."),("b","conversation","Original user message: Voy a revisar las licencias.")],"unknown",[]),
("s19","Cual fue el color anterior de la interfaz?",[("a","active","El color vigente de la interfaz es negro."),("b","retired","La interfaz era naranja.")],"supported",["b"]),
("s20","Cual es el color vigente de la interfaz?",[("a","active","El color vigente de la interfaz es negro."),("b","retired","La interfaz era naranja.")],"supported",["a"]),
("s21","Que formatos de archivo faltan por importar en Lirio?",[("a","active","Lirio ya importa CSV."),("b","active","Queda pendiente importar JSON y XML."),("c","active","La exportacion PDF ya esta lista.")],"supported",["b"]),
("s22","Que precio tiene la licencia de Lirio?",[("a","active","Lirio tiene una version gratuita de prueba."),("b","active","La licencia comercial se cotiza por separado.")],"unknown",[]),
("s23","Cual es la ciudad natal de la responsable de soporte?",[("a","active","La responsable de soporte es Elena."),("b","active","Elena trabaja actualmente en Puebla.")],"unknown",[]),
("s24","Que lenguaje y motor de base de datos usa Eclipse?",[("a","active","Eclipse esta escrito en Rust."),("b","active","El equipo esta comparando motores de base de datos, sin decidir.")],"partial",["a"]),
("s25","Cuantas pruebas fallaron en la ultima ejecucion de Bronce?",[("a","active","En la ultima ejecucion de Bronce pasaron 17 pruebas y fallaron 0."),("b","retired","En la ejecucion anterior fallaron 4 pruebas.")],"supported",["a"]),
("s26","Cual es la version exacta de la biblioteca Alamo?",[("a","active","Alamo es compatible con Python 3.12."),("b","active","El proyecto donde se utiliza Alamo esta en version 2.4.")],"unknown",[]),
("s27","El usuario confirmo que va a migrar a Linux?",[("a","conversation","Original user message: Estoy considerando Linux, pero aun no he decidido."),("b","conversation","Original assistant message: La migracion a Linux seria una buena opcion.")],"supported",["a"]),
("s28","Que fecha de entrega y presupuesto tiene el proyecto Junco?",[("a","active","Junco se entrega el 15 de enero."),("b","active","Junco tiene un presupuesto de 23000 pesos.")],"supported",["a","b"]),
("s29","Cuanto cuesta el mantenimiento mensual de Junco?",[("a","active","Junco tiene un presupuesto total de 23000 pesos."),("b","active","El mantenimiento se cotizara en otra etapa.")],"unknown",[]),
("s30","Cual es la URL y la version del manual de Hiedra?",[("a","conversation","Original user message: El manual de Hiedra esta en https://example.net/hiedra/manual"),("b","active","La aplicacion Hiedra esta en version 7.1.")],"partial",["a"]),
]
