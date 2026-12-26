// Owner CLI. No live repository modification is available from this command.
import {visibility} from '../web/visibility.mjs'

process.umask(0o077)
try{
  const [id,option,approval,...rest]=process.argv.slice(2)
  const preview=option==='--preview'
  if(rest.length||!(preview?approval===undefined:option==='--confirm-private'))throw Error()
  const result=await visibility(preview?{id,action:'preview'}:{id,action:'confirm-private',approval})
  console.log(JSON.stringify(result))
}catch(e){
  const code=/^[A-Z_]{2,42}$/.test(e?.code)?e.code:'INPUT'
  console.log(JSON.stringify({status:'blocked',code}))
  process.exitCode=2
}
