from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel


class ChatRequest(BaseModel):
    criancaId: str
    mensagem: str
    sessionId: Optional[str] = None


class ChatMessageResponse(BaseModel):
    id: str
    papel: str
    conteudo: str
    criadoEm: datetime

    class Config:
        from_attributes = True


class ChatResponse(BaseModel):
    sessionId: str
    resposta: ChatMessageResponse


class ChatSessionResponse(BaseModel):
    id: str
    criancaId: str
    titulo: Optional[str] = None
    criadoEm: datetime

    class Config:
        from_attributes = True


class ReportRequest(BaseModel):
    criancaId: str
    tipo: str = "resumo"  # resumo | dieta | completo


class ReportResponse(BaseModel):
    id: str
    criancaId: str
    tipo: str
    conteudo: str
    criadoEm: datetime

    class Config:
        from_attributes = True
