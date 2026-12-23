import React, {useState} from 'react';
import {Alert, Image, Pressable, Text, View} from 'react-native';
import {Button, Icon, Input, Pasture, gold, green, ink, muted, s} from './Controls';
import {today, withinTolerance} from './field.cjs';

export function RanchForm({select, first = false}) {
  const [name, setName] = useState('');
  const submit = () => name.trim() && select(name.trim());
  return <>
    {first && <>
      <Pasture/>
      <View style={{gap:8}}>
        <Text style={s.tiny}>CUADERNO DE CAMPO</Text>
        <Text style={s.heading}>Tu primer rancho</Text>
        <Text style={s.hint}>Registra fotos y pesajes para entrenar un modelo con los bovinos de tu rancho.</Text>
      </View>
    </>}
    <View style={first ? s.card : {gap:14}}>
      <Input label="Nombre del rancho" placeholder="Ej. La Esperanza" value={name}
        onChangeText={setName} onSubmitEditing={submit} returnKeyType="done"/>
      <Button icon={first ? 'arrow-right' : 'plus'} title={first ? 'Comenzar' : 'Agregar rancho'}
        disabled={!name.trim()} onPress={submit}/>
    </View>
    {first && <View style={s.row}>
      <Icon name="lock" size={17} color={muted}/>
      <Text style={[s.hint,{flex:1}]}>Funciona sin internet. Tú eliges si vinculas un equipo para compartir pesajes nuevos.</Text>
    </View>}
  </>;
}

function Photo({slot, uri, pick, clear}) {
  const side = slot ? 'Derecho' : 'Izquierdo';
  const choose = () => Alert.alert('Costado ' + side.toLowerCase(), 'Fotografía al bovino de perfil, con las cuatro patas visibles.', [
    {text:'Cancelar',style:'cancel'},
    {text:'Galería',onPress:() => pick(slot,false)},
    {text:'Cámara',onPress:() => pick(slot,true)},
  ]);
  return <View style={{flex:1}}>
    <Pressable accessibilityRole="button" accessibilityLabel={side + (uri ? ', cambiar foto' : ', agregar foto')}
      onPress={choose} style={{height:122,borderRadius:15,overflow:'hidden',borderWidth:1.5,
        borderColor:uri ? green : '#93B6A3',borderStyle:uri ? 'solid' : 'dashed',
        backgroundColor:'#F0F6EF',alignItems:'center',justifyContent:'center',gap:7}}>
      {uri ? <Image source={{uri}} style={{width:'100%',height:'100%'}} resizeMode="cover"/> : <>
        <Icon name="camera" size={25}/>
        <Text style={s.label}>{side}</Text>
        <Text style={{fontSize:12,color:muted}}>Cámara o galería</Text>
      </>}
    </Pressable>
    {!!uri && <Pressable onPress={() => clear(slot)} accessibilityLabel={'Quitar foto ' + side.toLowerCase()}
      accessibilityRole="button" hitSlop={6}
      style={{position:'absolute',right:5,top:5,borderRadius:20,backgroundColor:ink,padding:8}}>
      <Icon name="x" size={19} color="white"/>
    </Pressable>}
  </View>;
}

export function Register({draft, form, change, pick, clear, save}) {
  const props = key => ({value:form[key],onChangeText:value => change({...form,[key]:value})});
  const cm = Number(form.girth.replace(',','.'));
  return <>
    <Text style={s.heading}>Nuevo registro</Text>
    <View style={s.card}>
      <Input label="Arete o identificador" placeholder="Ej. 042" {...props('tag')}/>
      <View style={{gap:4}}>
        <Text style={s.label}>Fotos de perfil</Text>
        <Text style={s.hint}>Incluye el cuerpo completo. Basta un costado.</Text>
      </View>
      <View style={s.row}>
        {draft.map((uri,i) => <Photo key={i} slot={i} uri={uri} pick={pick} clear={clear}/>)}
      </View>
    </View>
    <View style={s.card}>
      <View style={s.spread}><Text style={s.sub}>Mediciones</Text><Text style={s.tiny}>OPCIONAL</Text></View>
      <View style={[s.row,{flexWrap:'wrap',alignItems:'stretch'}]}>
        <Input half label="Báscula de hoy" unit="kg" placeholder="450" {...props('kg')}/>
        <Input half label="Perímetro" unit="cm" placeholder="180" {...props('girth')}/>
      </View>
      <Text style={s.hint}>{cm > 0
        ? 'Se estimará con la cinta. Mide el tórax justo detrás de las patas delanteras.'
        : 'Sin perímetro se estima por foto. Anota solo pesos reales de báscula para entrenar.'}</Text>
      {cm > 0 && (cm < 153 || cm > 230) &&
        <Text style={{color:'#915010'}}>Fuera del rango estudiado de 153 a 230 cm. Verifica el resultado con báscula.</Text>}
    </View>
    <Button title="Estimar y guardar" icon="check-circle" onPress={save}/>
  </>;
}

function Score({label, result}) {
  return <View style={{gap:6}}>
    <View style={s.spread}><Text style={s.label}>{label}</Text>
      <Text style={[s.sub,{color:green}]}>{result.percent.toFixed(1)} %</Text></View>
    <Text style={s.hint}>{result.hits} de {result.n} dentro de ±10 % · Error medio absoluto de {result.maeKg.toFixed(1)} kg</Text>
  </View>;
}

export function Training({count, model, train, reset, register, modelError}) {
  const missing = Math.max(0, 5 - count);
  return <>
    <Text style={s.heading}>Entrenar en el rancho</Text>
    {modelError && <View style={s.card}>
      <Text style={s.hint}>No se pudo leer el ajuste de este rancho. Puedes quitarlo o volver a entrenar sin perder registros.</Text>
      <Button title="Quitar ajuste dañado" icon="refresh-ccw" secondary onPress={reset}/>
    </View>}
    <View style={s.banner}>
      <Text style={[s.tiny,{color:gold}]}>BOVINOS CON PESO REAL</Text>
      <Text style={{color:'white',fontSize:34,fontWeight:'800'}}>{count}
        <Text style={{fontSize:17,fontWeight:'500'}}>{missing ? ' / 5 para empezar' : ' disponibles'}</Text>
      </Text>
      <View style={{borderRadius:8,height:7,backgroundColor:'#406459'}}>
        <View style={{width:Math.min(100,count*20)+'%',height:7,borderRadius:8,backgroundColor:gold}}/>
      </View>
      <Text style={[s.hint,{color:'#E5EFE9'}]}>{missing
        ? 'Faltan ' + missing + (missing === 1 ? ' arete distinto con foto y peso.' : ' aretes distintos con foto y peso.')
        : 'Se usa el pesaje más reciente de cada arete, hasta 200 bovinos distintos.'}</Text>
    </View>
    <Button title={missing ? 'Registrar bovino' : model ? 'Volver a entrenar' : 'Entrenar en este teléfono'}
      icon={missing ? 'plus' : 'cpu'} onPress={missing ? register : train}/>
    {model && <View style={s.card}>
      <Text style={s.sub}>Último entrenamiento</Text>
      <Score label="Fotos" result={model.photos}/>
      {model.tape ? <Score label="Cinta" result={model.tape}/> :
        <Text style={s.hint}>Cinta local pendiente · {model.girthN} de 5 con perímetro y peso.</Text>}
      <Text style={s.hint}>Para evaluar, se aparta un bovino por turno. Estos resultados del rancho no garantizan el mismo acierto en otros animales.</Text>
      <Button title="Quitar ajuste local" icon="refresh-ccw" secondary onPress={reset}/>
    </View>}
    <View style={s.card}>
      <View style={s.row}><Icon name="info"/><Text style={s.sub}>Cómo mejorar el ajuste</Text></View>
      <Text style={s.hint}>Combina pesos bajos, medios y altos. Usa 30 o más bovinos si es posible. Repite el entrenamiento al añadir o corregir pesajes.</Text>
      <Text style={s.hint}>El teléfono ajusta el estimador de fotos. Con cinco bovinos que también tengan perímetro, ajusta la cinta por separado.</Text>
    </View>
  </>;
}

export function History({entries, weigh, remove, exportZip, register}) {
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(15);
  const matches = entries.filter(e => e.tag.toLowerCase().includes(query.trim().toLowerCase()));
  const date = today();
  return <>
    <View style={s.spread}><Text style={s.heading}>Historial</Text>
      <Text style={s.hint}>{entries.length} {entries.length === 1 ? 'registro' : 'registros'}</Text></View>
    {!entries.length ? <View style={s.card}>
      <Pasture/><Text style={s.sub}>Aún no hay capturas</Text>
      <Text style={s.hint}>Las estimaciones y los pesos de este rancho aparecerán aquí.</Text>
      <Button title="Nuevo registro" icon="plus" onPress={register}/>
    </View> : <>
      <Button title="Exportar fotos y pesajes" secondary icon="download" onPress={exportZip}/>
      <Input label="Buscar por arete" placeholder="Todos los bovinos" value={query} onChangeText={setQuery}/>
      {!matches.length && <Text style={s.hint}>No hay registros con ese arete.</Text>}
      {matches.slice(0,limit).map(e => {
        const hit = withinTolerance(e.estimated,e.kg);
        return <View key={e.id} style={s.card}>
          <View style={s.row}>
            <Image source={{uri:e.first}} style={{width:64,height:64,borderRadius:12}}/>
            <View style={{flex:1,gap:4}}>
              <Text style={s.sub}>{e.tag}</Text>
              <Text style={s.hint}>{e.date.split('-').reverse().join('/')} · {e.model}</Text>
            </View>
            <Pressable accessibilityLabel={'Eliminar registro de '+e.tag} accessibilityRole="button"
              style={s.touch} onPress={() => remove(e)}><Icon name="trash-2" color="#A34A34" size={19}/></Pressable>
          </View>
          <View style={s.spread}>
            <View><Text style={s.hint}>Estimado</Text><Text style={s.sub}>{e.estimated.toFixed(1)} kg</Text></View>
            <View><Text style={s.hint}>Báscula</Text><Text style={s.sub}>{e.kg ? e.kg+' kg' : 'Pendiente'}</Text></View>
          </View>
          {!!e.girth && <Text style={s.hint}>Perímetro torácico · {e.girth} cm</Text>}
          {hit !== null && <Text style={[s.label,{color:hit ? green : '#914411'}]}>
            {hit ? 'Dentro' : 'Fuera'} de ±10 % · Diferencia de {Math.abs(e.estimated-e.kg).toFixed(1)} kg
          </Text>}
          {e.date === date && <Button icon="edit-3" title={e.kg ? 'Corregir peso' : 'Añadir peso de hoy'}
            secondary onPress={() => weigh(e)}/>}
        </View>;
      })}
      {matches.length>limit && <Button secondary title="Ver más registros" onPress={() => setLimit(limit+15)}/>}
    </>}
  </>;
}
