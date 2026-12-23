import React, {useEffect, useRef, useState} from 'react';
import {
  ActivityIndicator, Alert, Keyboard, Modal, NativeModules, Pressable, ScrollView,
  StatusBar, Text, View,
} from 'react-native';
import {Button, Icon, Input, green, ink, muted, s} from './Controls';
import {History, RanchForm, Register, Training} from './Screens';
import {Team} from './Team';
import {capture, weight} from './field.cjs';

const {Campo} = NativeModules;
const blank = {tag:'', kg:'', girth:''};
const tabs = [['Registro','camera'], ['Entrenar','cpu'], ['Historial','clock'], ['Equipo','users']];

function confirm(title, message, action, accept) {
  Alert.alert(title, message, [
    {text:'Cancelar',style:'cancel'},
    {text:action, onPress:accept},
  ]);
}

export default function App() {
  const [data, setData] = useState(null);
  const [form, setForm] = useState(blank);
  const [tab, setTab] = useState(0);
  const [sheet, setSheet] = useState(null);
  const [kg, setKg] = useState('');
  const [busy, setBusy] = useState('');
  const locked = useRef(false);
  const scroll = useRef(null);

  function show(index) {
    Keyboard.dismiss();
    setTab(index);
    scroll.current?.scrollTo({y:0, animated:false});
  }

  // Bloqueo síncrono para que un doble toque nunca duplique un pesaje.
  async function run(label, job) {
    if (locked.current) return;
    locked.current = true;
    Keyboard.dismiss();
    setBusy(label);
    try {
      if (!Campo) throw new Error('Instala el APK de BoviScale Campo para Android.');
      const notice = job && await job();
      setData(await Campo.state(''));
      if (notice) Alert.alert(...notice);
    } catch (error) {
      Alert.alert('Revisa los datos', error.message || 'No se completó la operación.');
    } finally {
      locked.current = false;
      setBusy('');
    }
  }

  useEffect(() => {run('Abriendo el cuaderno…');}, []);
  const ranch = data?.ranch;
  function select(name) {
    if (name.toLowerCase() === ranch.toLowerCase()) return setSheet(null);
    const go = () => run('Abriendo rancho…', async () => {
      await Campo.selectRanch(name);
      setSheet(null);
      setForm(blank);
      show(0);
    });
    if (Object.values(form).some(Boolean) || data.draft.some(Boolean)) {
      confirm('¿Cambiar de rancho?', 'Se descartará el registro sin guardar.', 'Cambiar', go);
    } else go();
  }

  const save = () => run('Calculando el peso…', async () => {
    if (data.modelError) throw new Error('Abre Entrenar y quita o reemplaza el ajuste dañado antes de estimar.');
    const {tag, kg:real, girth} = capture(form, data.draft);
    const {estimated, model, seen} = await Campo.save(ranch, tag, real, girth);
    setForm(blank);
    show(0);
    const note = real ? 'Diferencia con la báscula de ' + Math.abs(real-estimated).toFixed(1) + ' kg.'
      : 'Puedes añadir el peso de báscula en Historial durante el día de hoy.';
    return [estimated.toFixed(1)+' kg estimados', tag+' · '+model+'\n\n'+note+
      (seen ? '\nEl animal ya se usó para entrenar. Exclúyelo al evaluar animales nuevos.' : '')];
  });

  const train = () => run('Entrenando y validando…', async () => {
    await Campo.train(ranch);
    return ['Ajuste guardado', 'Las próximas estimaciones de '+ranch+' usarán el nuevo ajuste local.'];
  });
  const reset = () => confirm('¿Quitar el ajuste?', 'Se conservarán las fotos y registros de '+ranch+'.', 'Quitar',
    () => run('Restableciendo…', async () => {await Campo.resetModel(ranch);}));
  const weigh = entry => {setKg(entry.kg ? String(entry.kg) : ''); setSheet(entry);};
  const saveWeight = () => run('Guardando peso…', async () => {
    await Campo.weigh(sheet.id, weight(kg,true));
    setSheet(null);
    return ['Peso guardado','Entrena de nuevo para incorporar este peso.'];
  });
  const remove = entry => confirm('¿Eliminar registro de '+entry.tag+'?',
    'Se borrarán la captura, sus fotos y el ajuste local. Si la captura está vinculada, se solicitará su baja en el siguiente envío. No se puede deshacer.', 'Eliminar',
    () => run('Eliminando…', async () => {await Campo.remove(ranch,entry.id);}));
  const exportZip = () => confirm('Exportar datos de '+ranch,
    'El ZIP contiene fotos, aretes y pesajes. Elige una ubicación privada.', 'Continuar',
    () => run('Preparando archivo…', async () => {
      if (await Campo.exportZip(ranch)) return ['Archivo guardado','Se exportó el historial del rancho.'];
    }));

  return <View style={s.root}>
    <StatusBar barStyle="dark-content" backgroundColor="#F6F7F1"/>
    <View style={[s.spread,{paddingHorizontal:20,paddingTop:14,paddingBottom:12}]}>
      <View style={s.row}>
        <View style={{backgroundColor:ink,borderRadius:13,padding:6}}>
          <Icon name="cow" size={29} color="#FFDA86"/>
        </View>
        <Text style={{fontSize:24,fontWeight:'900',letterSpacing:-1,color:ink}}>BoviScale
          <Text style={{fontSize:16,fontWeight:'500',letterSpacing:0,color:green}}> Campo</Text>
        </Text>
      </View>
      <Text style={[s.tiny,{backgroundColor:'#F9E9C6',color:'#825216',paddingVertical:6,
        paddingHorizontal:9,borderRadius:9,fontSize:10}]}>PRUEBAS</Text>
    </View>
    {!!ranch && <Pressable accessibilityRole="button" accessibilityLabel={'Cambiar rancho, '+ranch}
      onPress={() => setSheet('ranches')} style={[s.row,{marginHorizontal:20,paddingHorizontal:14,
        minHeight:48,backgroundColor:'#E1EEE2',borderRadius:14}]}>
      <Icon name="home" size={18}/>
      <Text numberOfLines={1} style={[s.label,{flex:1,fontSize:16}]}>{ranch}</Text>
      <Icon name="chevron-down"/>
    </Pressable>}
    <ScrollView ref={scroll} style={{flex:1}} contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
      {!data && !busy && <Button title="Volver a abrir" onPress={() => run('Cargando…')}/>}
      {data && !ranch && <RanchForm select={select} first/>}
      {!!ranch && tab === 0 && <Register form={form} change={setForm} draft={data.draft}
        pick={(i,camera) => run('Preparando foto…', async () => {await Campo.pick(i,camera);})}
        clear={i => run('Quitando foto…', async () => {await Campo.clearPhoto(i);})} save={save}/>}
      {!!ranch && tab === 1 && <Training count={data.count} model={data.model} modelError={data.modelError}
        train={train} reset={reset} register={() => show(0)}/>}
      {!!ranch && tab === 3 && <Team key={ranch} ranch={ranch}/>}
      {!!ranch && tab === 2 && <History entries={data.entries} register={() => show(0)}
        weigh={weigh} remove={remove} exportZip={exportZip}/>}
    </ScrollView>
    {!!ranch && <View style={[s.row,{backgroundColor:'white',padding:8,borderTopWidth:1,borderTopColor:'#DFE6DD'}]}>
      {tabs.map(([title,icon], i) => <Pressable key={title} accessibilityRole="tab"
        accessibilityState={{selected:tab===i}} onPress={() => show(i)}
        style={[s.tab,tab===i && {backgroundColor:'#E8F2E8'}]}>
        <Icon name={icon} color={tab===i ? green : muted} size={21}/>
        <Text style={{fontSize:13,fontWeight:tab===i ? '700' : '500',color:tab===i ? green : muted}}>{title}</Text>
      </Pressable>)}
    </View>}
    <Modal visible={!!sheet} transparent animationType="slide" onRequestClose={() => setSheet(null)}>
      <View style={s.shade}>
        <View style={s.sheet}>
          <View style={s.spread}>
            <Text style={[s.sub,{flex:1}]}>{sheet==='ranches' ? 'Mis ranchos' : 'Arete '+sheet?.tag}</Text>
            <Pressable accessibilityLabel="Cerrar" accessibilityRole="button" style={s.touch}
              onPress={() => setSheet(null)}><Icon name="x"/></Pressable>
          </View>
          <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{gap:12}}>
            {sheet==='ranches' ? <>
              {data?.ranches.map(name => <Pressable key={name} accessibilityRole="button"
                style={[s.spread,{minHeight:46}]} onPress={() => select(name)}>
                <Text style={[s.label,{flex:1}]}>{name}</Text>
                {name===ranch && <Icon name="check-circle"/>}
              </Pressable>)}
              <RanchForm select={select}/>
            </> : <>
              <Input label="Peso de báscula de hoy" value={kg} unit="kg" onChangeText={setKg}/>
              <Button title="Guardar peso" onPress={saveWeight} icon="check"/>
            </>}
          </ScrollView>
        </View>
      </View>
    </Modal>
    {!!busy && <View style={{position:'absolute',top:0,left:0,right:0,bottom:0,
      justifyContent:'center',alignItems:'center',backgroundColor:'#F6F7F1EB'}}>
      <ActivityIndicator size="large" color={green}/>
      <Text style={[s.label,{marginTop:15}]}>{busy}</Text>
    </View>}
  </View>;
}
