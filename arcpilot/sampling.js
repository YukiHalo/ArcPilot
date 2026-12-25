// D5 lab only. Arguments are JSON inserted by sampling.py, never user code.
const {project, page, before, group, parts, notes, frame} = request;
const check = (value, what) => { if (!value) throw Error(what); return value; };
async function scope() {
    const p = await eda.dmt_Project.getCurrentProjectInfo();
    const d = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    const boards = p?.data.filter(x => x.itemType === "Board");
    check(p?.uuid === project && ["ArcPilot-D5-Sampling", "ArcPilot-D5-Sampling-Repeat"].includes(p.friendlyName) &&
        boards.length === 1 && boards[0].name === "Board1" && boards[0].schematic.page.length === 1 &&
        boards[0].schematic.page[0].uuid === page &&
        d?.uuid === page && d.parentProjectUuid === project && d.documentType === 1, "scope");
}
async function source() {
    await scope();
    check((await eda.sch_Document.waitForAllDocsConsistent()).ok, "document busy");
    const raw = await eda.sys_FileManager.getDocumentSource();
    check(raw?.startsWith('{"type":"DOCHEAD"') && raw.includes("\n"), "invalid source");
    return raw.slice(raw.indexOf("\n") + 1);
}
async function styleParts() {
    const attr=eda.sch_PrimitiveAttribute;
    for (const c of await eda.sch_PrimitiveComponent.getAll()) {
        const x=c.getState_X(), y=c.getState_Y();
        const p=parts.find(p=>p.ref===c.getState_Designator());
        const port=c.getState_ComponentType()==="netport" && Math.abs(y-parts[0].y)<=5;
        if (!p && !port) continue;
        const fields=await attr.getAll(c.getState_PrimitiveId());
        for(const a of fields) {
            const key=a.getState_Key();
            if(key!=="Name" && (port || key!=="Designator")) continue;
            const dy=p?.ref.startsWith("J")?28:19;
            const props=port ? {x:x+(c.getState_Rotation()===0?56:-56),y,fontSize:10} :
                {x,y:y+(key==="Designator"?dy:-dy),fontSize:12};
            check(await attr.modify(a.getState_PrimitiveId(),
                {...props,alignMode:5,valueVisible:true}),"annotation");
        }
    }
}
if (request.mode === "read") return await source();
if (request.mode === "drc") {
    await source();
    return {strict:await eda.sch_Drc.check(true,false,false),
            errors:await eda.sch_Drc.check(true,false,true)};
}
if (request.mode === "net") {
    await source();
    const file = await eda.sch_ManufactureData.getNetlistFile("Sampling","JLCEDA");
    return JSON.parse(await file.text());
}
if (request.mode === "objects") {
    await source();
    const objects = [];
    for (const c of await eda.sch_PrimitiveComponent.getAll()) {
        if (c.getState_ComponentType() === "sheet") continue;
        const attrs = await eda.sch_PrimitiveAttribute.getAll(c.getState_PrimitiveId());
        const a = attrs.find(x=>x.getState_Key()==="Name");
        objects.push({type:c.getState_ComponentType(),ref:c.getState_Designator(),
            x:c.getState_X(),y:c.getState_Y(),rotation:c.getState_Rotation(),
            pins:(await c.getAllPins()).map(p=>[p.getState_PinNumber(),p.getState_X(),p.getState_Y()]),
            label:a && [a.getState_Value(),a.getState_ValueVisible(),a.getState_X(),a.getState_Y()]});
    }
    const wires=(await eda.sch_PrimitiveWire.getAll()).map(w=>[w.getState_Line(),w.getState_Net()]);
    return {objects,wires};
}
check(request.mode==="draw" && ["A","B"].includes(group),"operation");
await scope();
const ids = [...new Set(parts.map(p=>p.sku))];
const found = await eda.lib_Device.getByLcscIds(ids);
const dev = new Map(found.map(v=>[v.otherProperty["Supplier Part"],v]));
check(found.length===ids.length && ids.every(n=>dev.has(n)), "library");
check(await source() === before, "page changed");
const comp=eda.sch_PrimitiveComponent;
for (const p of parts) {
    const c=check(await comp.create(dev.get(p.sku),p.x,p.y,undefined,0,p.mirror),"place");
    check(await comp.modify(c.getState_PrimitiveId(),{designator:p.ref}),"number");
    const pins=await c.getAllPins();
    check(pins.length===2,"pin count");
    for (const [num,net,side] of p.pins) {
        const pin=check(pins.find(k=>k.getState_PinNumber()===num),"pin number");
        const x=pin.getState_X(), y=pin.getState_Y(), end=x+20*side;
        check((x-p.x)*side>0,"pin orientation");
        check(await eda.sch_PrimitiveWire.create([x,y,end,y]),"wire");
        if (p.ref.startsWith("J") && net==="GND") {
            check(await comp.createNetFlag("Ground",net,end,y),"ground");
        } else {
            const port=check(await comp.createNetPort("BI",net,end,y,side===1?0:180),"port");
            check(port.getState_X()===end && port.getState_Y()===y,"port moved");
        }
    }
}
await styleParts();
for(const [x,y,text,size,color,bold,align] of notes) {
    check(await eda.sch_PrimitiveText.create(x,y,text,0,color,null,size,bold,false,false,align),"note");
}
check(await eda.sch_PrimitiveRectangle.create(...frame,8,0,"#6384AA",null,1),"border");
await scope();
check(await eda.sch_Document.save(),"save");
return group;
