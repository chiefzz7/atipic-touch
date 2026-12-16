import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.core.database import get_session
from app.core.dependencies import get_current_professional
from app.models.domain import ChatMessage, ChatSession, Report, Usuario
from app.routes.log_routes import verificar_acesso_crianca
from app.schemas.ai_schema import (
    ChatMessageResponse, ChatRequest, ChatResponse, ChatSessionResponse,
    ReportRequest, ReportResponse,
)
from app.services import ai_service

router = APIRouter(prefix="/api/ai", tags=["IA"])

MAX_HISTORICO = 20


def _sessao_do_profissional(session: Session, session_id: str, prof: Usuario) -> ChatSession:
    s = session.get(ChatSession, session_id)
    if not s or s.profissionalId != prof.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversa não encontrada.")
    return s


@router.post("/chat", response_model=ChatResponse)
def conversar(
    body: ChatRequest,
    prof: Usuario = Depends(get_current_professional),
    session: Session = Depends(get_session),
):
    if not body.mensagem.strip():
        raise HTTPException(400, "Mensagem vazia.")
    crianca = verificar_acesso_crianca(session, prof, body.criancaId)

    if body.sessionId:
        sessao = _sessao_do_profissional(session, body.sessionId, prof)
        if sessao.criancaId != crianca.id:
            raise HTTPException(400, "Conversa pertence a outra criança.")
    else:
        sessao = ChatSession(
            id=str(uuid.uuid4()), profissionalId=prof.id,
            criancaId=crianca.id, titulo=body.mensagem.strip()[:60],
        )
        session.add(sessao)
        session.commit()

    anteriores = session.exec(
        select(ChatMessage).where(ChatMessage.sessionId == sessao.id)
        .order_by(ChatMessage.criadoEm)
    ).all()[-MAX_HISTORICO:]
    historico = [{"papel": m.papel, "conteudo": m.conteudo} for m in anteriores]

    contexto = ai_service.montar_contexto(session, crianca)
    texto = ai_service.chamar_gemini(contexto, historico, body.mensagem)

    session.add(ChatMessage(id=str(uuid.uuid4()), sessionId=sessao.id, papel="user", conteudo=body.mensagem))
    resposta = ChatMessage(id=str(uuid.uuid4()), sessionId=sessao.id, papel="assistant", conteudo=texto)
    session.add(resposta)
    session.commit()
    session.refresh(resposta)
    return ChatResponse(sessionId=sessao.id, resposta=resposta)


@router.get("/sessions/crianca/{crianca_id}", response_model=List[ChatSessionResponse])
def listar_conversas(
    crianca_id: str,
    prof: Usuario = Depends(get_current_professional),
    session: Session = Depends(get_session),
):
    verificar_acesso_crianca(session, prof, crianca_id)
    return session.exec(
        select(ChatSession).where(
            ChatSession.criancaId == crianca_id, ChatSession.profissionalId == prof.id
        ).order_by(ChatSession.criadoEm.desc())
    ).all()


@router.get("/sessions/{session_id}/messages", response_model=List[ChatMessageResponse])
def mensagens_da_conversa(
    session_id: str,
    prof: Usuario = Depends(get_current_professional),
    session: Session = Depends(get_session),
):
    _sessao_do_profissional(session, session_id, prof)
    return session.exec(
        select(ChatMessage).where(ChatMessage.sessionId == session_id)
        .order_by(ChatMessage.criadoEm)
    ).all()


@router.post("/reports", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
def gerar_relatorio(
    body: ReportRequest,
    prof: Usuario = Depends(get_current_professional),
    session: Session = Depends(get_session),
):
    if body.tipo not in ai_service.INSTRUCOES_RELATORIO:
        raise HTTPException(400, "Tipo inválido. Use: resumo, dieta ou completo.")
    crianca = verificar_acesso_crianca(session, prof, body.criancaId)
    contexto = ai_service.montar_contexto(session, crianca)
    texto = ai_service.chamar_gemini(contexto, [], ai_service.INSTRUCOES_RELATORIO[body.tipo])

    rel = Report(id=str(uuid.uuid4()), profissionalId=prof.id, criancaId=crianca.id, tipo=body.tipo, conteudo=texto)
    session.add(rel)
    session.commit()
    session.refresh(rel)
    return rel


@router.get("/reports/crianca/{crianca_id}", response_model=List[ReportResponse])
def listar_relatorios(
    crianca_id: str,
    prof: Usuario = Depends(get_current_professional),
    session: Session = Depends(get_session),
):
    verificar_acesso_crianca(session, prof, crianca_id)
    return session.exec(
        select(Report).where(Report.criancaId == crianca_id, Report.profissionalId == prof.id)
        .order_by(Report.criadoEm.desc())
    ).all()
