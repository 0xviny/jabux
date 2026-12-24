import jabu/http: Request, Response
import jabu/json
import "jabux/api": json_ok, json_created, json_error

// GET /api/tarefas
pub fn get(req: Request): Response {
    return json_ok("\{\"tarefas\": [\"Aprender Jabu\", \"Criar um componente .tsx\", \"Publicar o site\"]\}")
}

// POST /api/tarefas com {"titulo": "..."}
pub fn post(req: Request): Response {
    let dados = json.parse(req.body) catch e {
        return json_error(400, "mande um JSON válido: {e}")
    }
    let titulo = json.text(dados, "titulo") ?? ""
    if titulo.trim() == "" {
        return json_error(422, "campo 'titulo' é obrigatório")
    }
    var corpo = json.object()
    corpo = json.set(corpo, "titulo", json.str(titulo.trim()))
    corpo = json.set(corpo, "feita", json.boolean(false))
    return json_created(json.encode(corpo))
}
