import React from 'react';
import AIChatScreen from '../screens/AIChat';
import useTitle from '../hooks/useTitle';

export default function AIRoute() {
  useTitle('Atipic Touch - Assistente IA');
  return <AIChatScreen />;
}
