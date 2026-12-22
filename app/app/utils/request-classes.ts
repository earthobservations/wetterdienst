/**
 * The request class of each network of the library, by `provider/network`: what the Python snippet of "Get this data" imports (GH-4801), as the README and the docs do
 * (`from wetterdienst.provider.dwd.observation import DwdObservationRequest`). The import path of a request class is frozen by `docs/usage/compatibility.md`.
 *
 * The backend does not serve the path (`GET /api/providers` has no class), and the registry is Python's (`Wetterdienst.registry` in `src/wetterdienst/api.py`), so this is a
 * table of the app's own, kept in the lazy chunk of the dialog (nothing imports it but `data-request.ts` and the home page, which counts its providers from it for the placeholders of the chips). `tests/ui/test_app_get_this_data.py` holds it to the registry in
 * both directions: a network without an entry, an entry of a network that is gone and a path that differs all fail there. The standalone networks (`dwd/radar`, `dwd/alerts`,
 * `dwd/storm_cells`) have no stations or values and are not here.
 */
export const REQUEST_CLASSES: Readonly<Record<string, string>> = {
  'aemet/observation': 'wetterdienst.provider.aemet.observation.AemetObservationRequest',
  'chmi/observation': 'wetterdienst.provider.chmi.observation.ChmiObservationRequest',
  'dmi/observation': 'wetterdienst.provider.dmi.observation.DmiObservationRequest',
  'dwd/observation': 'wetterdienst.provider.dwd.observation.DwdObservationRequest',
  'dwd/mosmix': 'wetterdienst.provider.dwd.mosmix.DwdMosmixRequest',
  'dwd/dmo': 'wetterdienst.provider.dwd.dmo.DwdDmoRequest',
  'dwd/road': 'wetterdienst.provider.dwd.road.DwdRoadRequest',
  'dwd/swsmos': 'wetterdienst.provider.dwd.swsmos.DwdSwsmosRequest',
  'dwd/poi': 'wetterdienst.provider.dwd.poi.DwdPoiRequest',
  'dwd/uvi': 'wetterdienst.provider.dwd.uvi.DwdUviRequest',
  'dwd/phenology': 'wetterdienst.provider.dwd.phenology.DwdPhenologyRequest',
  'dwd/pollen': 'wetterdienst.provider.dwd.pollen.DwdPollenRequest',
  'dwd/derived': 'wetterdienst.provider.dwd.derived.DwdDerivedRequest',
  'eccc/observation': 'wetterdienst.provider.eccc.observation.EcccObservationRequest',
  'fmi/observation': 'wetterdienst.provider.fmi.observation.FmiObservationRequest',
  'hungaromet/observation': 'wetterdienst.provider.hungaromet.observation.HungaroMetObservationRequest',
  'imgw/hydrology': 'wetterdienst.provider.imgw.hydrology.ImgwHydrologyRequest',
  'imgw/meteorology': 'wetterdienst.provider.imgw.meteorology.ImgwMeteorologyRequest',
  'ipma/observation': 'wetterdienst.provider.ipma.observation.IpmaObservationRequest',
  'knmi/observation': 'wetterdienst.provider.knmi.observation.KnmiObservationRequest',
  'lhmt/observation': 'wetterdienst.provider.lhmt.observation.LhmtObservationRequest',
  'noaa/ghcn': 'wetterdienst.provider.noaa.ghcn.NoaaGhcnRequest',
  'nrcs/snotel': 'wetterdienst.provider.nrcs.snotel.NrcsSnotelRequest',
  'rmi/observation': 'wetterdienst.provider.rmi.observation.RmiObservationRequest',
  'wsv/pegel': 'wetterdienst.provider.wsv.pegel.WsvPegelRequest',
  'ea/hydrology': 'wetterdienst.provider.ea.hydrology.EAHydrologyRequest',
  'nws/observation': 'wetterdienst.provider.nws.observation.NwsObservationRequest',
  'eaufrance/hubeau': 'wetterdienst.provider.eaufrance.hubeau.HubeauRequest',
  'geosphere/observation': 'wetterdienst.provider.geosphere.observation.GeosphereObservationRequest',
  'meteofrance/synop': 'wetterdienst.provider.meteofrance.synop.MeteoFranceSynopRequest',
  'meteofrance/observation': 'wetterdienst.provider.meteofrance.observation.MeteoFranceObservationRequest',
  'meteoswiss/observation': 'wetterdienst.provider.meteoswiss.observation.MeteoswissObservationRequest',
  'metno/frost': 'wetterdienst.provider.metno.frost.MetnoFrostRequest',
  'metoffice/observation': 'wetterdienst.provider.metoffice.observation.MetOfficeObservationRequest',
  'smhi/observation': 'wetterdienst.provider.smhi.observation.SmhiObservationRequest',
}

/** The module and the class of the network's request class, or null for a network this table does not know */
export function requestClassOf(provider: string, network: string): { module: string, name: string } | null {
  const path = REQUEST_CLASSES[`${provider}/${network}`]
  if (!path)
    return null
  const dot = path.lastIndexOf('.')
  return { module: path.slice(0, dot), name: path.slice(dot + 1) }
}
