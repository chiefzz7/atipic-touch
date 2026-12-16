import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  View, Text, ScrollView, TextInput, TouchableOpacity, ActivityIndicator,
} from 'react-native';
import Feather from '@expo/vector-icons/Feather';
import AsyncStorage from '@react-native-async-storage/async-storage';

import DashboardLayout from '../../components/layout/DashboardLayout';
import Toast from '../../components/common/Toast';
import { KEYS } from '../../services/api';
import {
  sendChatMessage, listSessions, getSessionMessages, generateReport,
} from '../../services/aiService';

const ATALHOS = [
  { label: 'Resumo clínico', tipo: 'resumo', icon: 'file-text' },
  { label: 'Sugerir dieta', tipo: 'dieta', icon: 'heart' },
  { label: 'Relatório completo', tipo: 'completo', icon: 'clipboard' },
];

const PERGUNTAS = [
  'Quais alimentos a criança mais rejeita e por quê?',
  'Que padrões sensoriais você identifica?',
  'Sugira novos alimentos com base no que ela aceita.',
];

/** Renderização mínima de markdown: títulos, listas e **negrito**. */
function Inline({ text, style }) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return (
    <Text className={style}>
      {parts.map((p, i) =>
        p.startsWith('**') && p.endsWith('**') ? (
          <Text key={i} className="font-bold">{p.slice(2, -2)}</Text>
        ) : (
          p
        )
      )}
    </Text>
  );
}

function Markdown({ text }) {
  return (
    <View>
      {text.split('\n').map((raw, i) => {
        const line = raw.trimEnd();
        if (!line.trim()) return <View key={i} className="h-2" />;
        if (/^-{3,}$/.test(line.trim())) return <View key={i} className="h-px bg-[#DDD3B9] my-2" />;
        const h = line.match(/^#{1,4}\s+(.*)/);
        if (h) return <Inline key={i} text={h[1].replace(/\*\*/g, '')} style="text-[15px] font-extrabold text-[#212134] mt-2 mb-1" />;
        const li = line.match(/^\s*[*-]\s+(.*)/);
        if (li) {
          return (
            <View key={i} className="flex-row mb-1 pl-2">
              <Text className="text-[#528F33] mr-2">•</Text>
              <View className="flex-1"><Inline text={li[1]} style="text-[14px] text-[#212134] leading-5" /></View>
            </View>
          );
        }
        return <Inline key={i} text={line} style="text-[14px] text-[#212134] leading-5 mb-1" />;
      })}
    </View>
  );
}

function Bubble({ msg }) {
  const user = msg.papel === 'user';
  return (
    <View className={`mb-3 ${user ? 'items-end' : 'items-start'}`}>
      <View
        className={`max-w-[88%] px-4 py-3 rounded-[16px] ${
          user ? 'bg-[#528F33]' : 'bg-white border border-[#DDD3B9]'
        }`}
      >
        {user ? (
          <Text className="text-white text-[14px] leading-5">{msg.conteudo}</Text>
        ) : (
          <Markdown text={msg.conteudo} />
        )}
      </View>
    </View>
  );
}

export default function AIChatScreen() {
  const [child, setChild] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [sessionId, setSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState(null);
  const scrollRef = useRef(null);

  const refreshSessions = useCallback(async (criancaId) => {
    try {
      setSessions(await listSessions(criancaId));
    } catch {
      /* histórico é opcional */
    }
  }, []);

  useEffect(() => {
    AsyncStorage.getItem(KEYS.child).then((data) => {
      if (!data) {
        setError('Nenhuma criança selecionada. Escolha um paciente primeiro.');
        return;
      }
      const c = JSON.parse(data);
      setChild(c);
      refreshSessions(c.id);
    });
  }, [refreshSessions]);

  useEffect(() => {
    scrollRef.current?.scrollToEnd({ animated: true });
  }, [messages, busy]);

  const run = async (fn) => {
    setBusy(true);
    setError('');
    try {
      await fn();
    } catch (e) {
      setError(e.message || 'Erro ao falar com a IA.');
    } finally {
      setBusy(false);
    }
  };

  const enviar = (texto) => {
    const mensagem = (texto ?? input).trim();
    if (!mensagem || busy || !child) return;
    setInput('');
    setMessages((m) => [...m, { id: `tmp-${Date.now()}`, papel: 'user', conteudo: mensagem }]);
    run(async () => {
      const res = await sendChatMessage({ criancaId: child.id, mensagem, sessionId });
      setSessionId(res.sessionId);
      setMessages((m) => [...m, res.resposta]);
      if (!sessionId) refreshSessions(child.id);
    });
  };

  const gerar = (atalho) => {
    if (busy || !child) return;
    setMessages((m) => [...m, { id: `tmp-${Date.now()}`, papel: 'user', conteudo: `Gerar: ${atalho.label}` }]);
    run(async () => {
      const rel = await generateReport({ criancaId: child.id, tipo: atalho.tipo });
      setMessages((m) => [...m, { id: rel.id, papel: 'assistant', conteudo: rel.conteudo }]);
      setToast({ message: 'Relatório salvo no histórico.', type: 'success' });
    });
  };

  const abrirSessao = (s) =>
    run(async () => {
      setSessionId(s.id);
      setMessages(await getSessionMessages(s.id));
    });

  const novaConversa = () => {
    setSessionId(null);
    setMessages([]);
    setError('');
  };

  return (
    <DashboardLayout>
      <Toast toast={toast} onHide={() => setToast(null)} />
      <View className="flex-1 bg-[#FFFCEF] px-5 py-6 lg:px-8 lg:py-8">
        <View className="flex-row justify-between items-start mb-4">
          <View className="flex-1">
            <Text className="text-[30px] font-extrabold text-[#212134] tracking-tight">Assistente IA</Text>
            <Text className="text-[15px] text-[#6B6554] font-medium mt-1">
              {child ? `Paciente: ${child.nome}` : 'Converse sobre os dados da criança'}
            </Text>
          </View>
          <TouchableOpacity
            onPress={novaConversa}
            className="flex-row items-center bg-white border border-[#A3C78B] px-4 h-11 rounded-[12px] hover:bg-[#EEF5E8]"
          >
            <Feather name="plus" size={16} color="#528F33" />
            <Text className="ml-2 text-[14px] font-bold text-[#528F33]">Nova conversa</Text>
          </TouchableOpacity>
        </View>

        <View className="flex-row flex-wrap gap-2 mb-3">
          {ATALHOS.map((a) => (
            <TouchableOpacity
              key={a.tipo}
              onPress={() => gerar(a)}
              disabled={busy || !child}
              className={`flex-row items-center bg-white border border-[#DCE7D2] px-3 h-10 rounded-[12px] hover:bg-[#F3F7EE] ${busy ? 'opacity-50' : ''}`}
            >
              <Feather name={a.icon} size={15} color="#528F33" />
              <Text className="ml-2 text-[13px] font-bold text-[#212134]">{a.label}</Text>
            </TouchableOpacity>
          ))}
        </View>

        {sessions.length > 0 ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} className="mb-3 max-h-10 flex-grow-0">
            {sessions.map((s) => (
              <TouchableOpacity
                key={s.id}
                onPress={() => abrirSessao(s)}
                className={`px-3 h-8 mr-2 rounded-full justify-center border ${
                  s.id === sessionId ? 'bg-[#528F33] border-[#528F33]' : 'bg-white border-[#DDD3B9]'
                }`}
              >
                <Text numberOfLines={1} className={`text-[12px] max-w-[180px] ${s.id === sessionId ? 'text-white font-bold' : 'text-[#6B6554]'}`}>
                  {s.titulo || 'Conversa'}
                </Text>
              </TouchableOpacity>
            ))}
          </ScrollView>
        ) : null}

        <View className="flex-1 bg-[#F8F3E3] border border-[#DDD3B9] rounded-[16px] overflow-hidden">
          <ScrollView ref={scrollRef} className="flex-1 px-4 pt-4" showsVerticalScrollIndicator={false}>
            {messages.length === 0 && !busy ? (
              <View className="items-center py-8">
                <Feather name="message-circle" size={36} color="#A3C78B" />
                <Text className="mt-3 text-[15px] font-bold text-[#212134]">Como posso ajudar?</Text>
                <Text className="mt-1 mb-4 text-[13px] text-[#6B6554] text-center">
                  Os dados são enviados sem o nome da criança. A IA é apoio e não substitui a avaliação clínica.
                </Text>
                {PERGUNTAS.map((p) => (
                  <TouchableOpacity
                    key={p}
                    onPress={() => enviar(p)}
                    className="bg-white border border-[#DCE7D2] px-4 py-2 rounded-[12px] mb-2 hover:bg-[#EEF5E8]"
                  >
                    <Text className="text-[13px] text-[#212134]">{p}</Text>
                  </TouchableOpacity>
                ))}
              </View>
            ) : null}
            {messages.map((m) => <Bubble key={m.id} msg={m} />)}
            {busy ? (
              <View className="flex-row items-center mb-3">
                <ActivityIndicator size="small" color="#528F33" />
                <Text className="ml-2 text-[13px] text-[#6B6554]">A IA está analisando os dados...</Text>
              </View>
            ) : null}
            {error ? (
              <View className="flex-row items-center bg-[#FDECEA] px-3 py-2 rounded-[12px] mb-3">
                <Feather name="alert-circle" size={16} color="#D9534F" />
                <Text className="ml-2 flex-1 text-[13px] text-[#D9534F]">{error}</Text>
              </View>
            ) : null}
          </ScrollView>

          <View className="flex-row items-center p-3 border-t border-[#DDD3B9] bg-white">
            <TextInput
              value={input}
              onChangeText={setInput}
              onSubmitEditing={() => enviar()}
              placeholder="Pergunte sobre a criança..."
              placeholderTextColor="#9A9279"
              editable={!busy && !!child}
              returnKeyType="send"
              className="flex-1 h-11 px-4 rounded-[12px] bg-[#FFFCEF] border border-[#DDD3B9] text-[14px] text-[#212134] outline-none"
            />
            <TouchableOpacity
              onPress={() => enviar()}
              disabled={busy || !input.trim() || !child}
              accessibilityLabel="Enviar"
              className={`ml-3 w-11 h-11 rounded-[12px] bg-[#528F33] items-center justify-center ${busy || !input.trim() ? 'opacity-50' : 'hover:bg-[#467A2B]'}`}
            >
              <Feather name="send" size={18} color="#FFFFFF" />
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </DashboardLayout>
  );
}
