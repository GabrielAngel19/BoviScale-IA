import React, {useEffect, useState} from 'react';
import {Alert, NativeModules, Text, View} from 'react-native';
import {Button, Icon, Input, gold, muted, s} from './Controls';

const {Campo} = NativeModules;

export function Team({ranch}) {
  const [status, setStatus] = useState(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    const refresh = () => Campo.teamStatus(ranch).then(value => {
      if (alive) {setStatus(value); setError('');}
    }).catch(() => {if (alive) setError('No se pudo consultar el estado del equipo.');});
    refresh();
    const interval = setInterval(refresh, 4000);
    return () => {alive = false; clearInterval(interval);};
  }, [ranch]);

  async function change(action) {
    if (busy) return;
    setBusy(true);
    setMessage('');
    try {
      if (action === 'link') {
        await Campo.linkTeam(ranch, code.trim());
        setCode('');
      } else await Campo.manageTeam(ranch, action);
      setStatus(await Campo.teamStatus(ranch));
      if (action === 'send') setMessage('Envío programado. Android lo intentará cuando haya conexión.');
    } catch (err) {
      Alert.alert('Equipo', err.message || 'Revisa la conexión y el código.');
    } finally {setBusy(false);}
  }

  const ask = (title, details, action, label) => Alert.alert(title, details, [
    {text:'Cancelar',style:'cancel'}, {text:label,onPress:() => change(action)},
  ]);

  return <>
    <Text style={s.heading}>Equipo</Text>
    {!!error && <Text style={s.hint}>{error}</Text>}
    {status && !status.linked && <>
      <View style={s.card}>
        <View style={s.row}><Icon name="lock" color={muted}/><Text style={s.sub}>Solo en este teléfono</Text></View>
        <Text style={s.hint}>Para colaborar en {ranch}, pide al administrador un código para este teléfono. Vincúlalo con internet antes de salir al campo.</Text>
        <Input label="Código del equipo" placeholder="Pega aquí el código BS1-…" value={code}
          secureTextEntry autoCapitalize="none" autoComplete="off" maxLength={64} editable={!busy} onChangeText={setCode}/>
        <Button title={busy ? 'Vinculando…' : 'Vincular este rancho'} icon="link" disabled={busy || !code.trim()}
          onPress={() => ask('¿Compartir pesajes de '+ranch+'?', 'Confirma que el código corresponde a este rancho. Se enviarán automáticamente los registros nuevos con báscula, incluso por datos móviles. Tu historial anterior seguirá privado.', 'link', 'Aceptar y vincular')}/>
      </View>
    </>}
    {status?.linked && <>
      <View style={s.banner}>
        <Text style={[s.tiny,{color:gold}]}>{status.paused ? 'ENVÍOS EN PAUSA' : 'EQUIPO VINCULADO'} · {status.group}</Text>
        <Text style={{fontSize:28,fontWeight:'800',color:'white'}}>{status.pending === 0 ? 'Sin pendientes' : status.pending+' por enviar'}</Text>
        <Text style={[s.hint,{color:'#E5EFE9'}]}>{status.lastSuccess
          ? 'Última confirmación · '+new Date(status.lastSuccess).toLocaleString('es-MX')
          : 'Aún no se ha confirmado ningún envío.'}</Text>
      </View>
      <View style={s.card}>
        <Text style={s.sub}>{status.paused ? 'Capturas privadas' : 'Envío automático'}</Text>
        <Text style={s.hint}>{status.paused
          ? 'Las capturas nuevas se quedan en el teléfono. Al reanudar se enviarán los pendientes, incluidas correcciones y bajas de registros vinculados.'
          : 'Trabaja sin señal. Cuando vuelva internet, Android enviará los pesajes pendientes, incluso por datos móviles. Puede tardar unos minutos.'}</Text>
        {!status.paused && status.pending > 0 && <>
          {!!(status.error || message) && <Text style={s.hint}>{status.error || message}</Text>}
          <Button title="Solicitar envío" icon="refresh-cw" onPress={() => change('send')} disabled={busy}/>
        </>}
        <Text style={s.label}>{status.shareTags ? 'Aretes visibles para el administrador' : 'Aretes privados'}</Text>
        <Button title={status.shareTags ? 'Ocultar aretes' : 'Compartir aretes'} secondary
          disabled={busy} icon={status.shareTags ? 'eye-off' : 'eye'}
          onPress={() => status.shareTags
          ? ask('¿Ocultar aretes?', 'El servidor retirará los aretes de los pesajes y estimaciones guardados de este teléfono, y limpiará su actividad en vivo. Los pesos y resultados se conservarán.', 'hide', 'Ocultar')
            : ask('¿Compartir aretes de '+ranch+'?', 'El administrador podrá ver el arete original de los pesajes vinculados que conservas aquí y de los nuevos. Las fotos y capturas privadas quedan en el teléfono.', 'share', 'Compartir')}/>
        <Button title={status.paused ? 'Reanudar envíos' : 'Pausar envíos'} secondary
          icon={status.paused ? 'play' : 'pause'} disabled={busy}
          onPress={() => change(status.paused ? 'resume' : 'pause')}/>
      </View>
    </>}
    <View style={s.card}>
      <Text style={s.sub}>Qué recibe el equipo</Text>
      <Text style={s.hint}>Al vincularlo, cada estimación con WiFi e internet se muestra en el panel: resultado, método, fecha, perímetro y peso de báscula si lo anotaste. La última actividad dura hasta una hora. No se envían fotos para esta vista.</Text>
      <Text style={s.hint}>Los pesajes listos para entrenar también comparten datos numéricos de las fotos. El arete original solo se envía si activas Compartir aretes. Las fotos y el nombre local del rancho permanecen aquí. Usa el mismo arete en todos los teléfonos del rancho.</Text>
      <Text style={s.hint}>Desde cinco bovinos distintos con báscula, el servidor entrena un ajuste del rancho. El ajuste de este teléfono se controla en Entrenar.</Text>
      {status?.linked && <Button title="Desvincular teléfono" secondary icon="unlink" disabled={busy}
        onPress={() => ask('¿Desvincular '+ranch+'?', 'Se descartarán los envíos pendientes. El historial del teléfono y lo que ya recibió el servidor se conservarán. Un envío en curso podría completarse.', 'unlink', 'Desvincular')}/>}
    </View>
  </>;
}
