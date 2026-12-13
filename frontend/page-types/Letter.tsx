import Stack from "@mui/material/Stack";
import { TFindPageData, TLetter } from "../app/types";
import Typography from "@mui/material/Typography";
import Container from "@mui/material/Container";
import Grid from "@mui/material/Grid";
import { getTranslations } from "next-intl/server";
import { djangoFetchData } from "@/app/utils";
import { INDIVIDU_FIELDS, PLACE_FIELDS } from "@/app/constants";
import PersonChip from "@/format/PersonChip";
import RichText from "@/components/RichText";
import Paper from "@mui/material/Paper";
import LetterImagesReader from "@/components/LetterImagesReader";
import SpaceTime from "@/format/SpaceTime";
import DividedStack from "@/components/DividedStack";
import Empty from "@/components/Empty";
import Metadata, { getFilteredRows } from "@/components/Metadata";
import PlaceChip from "@/format/PlaceChip";
import Box from "@mui/material/Box";
import OurLink from "@/components/OurLink";
import Citation from "@/components/Citation";
import UserLink from "@/components/UserLink";

export default async function Letter({
  findPageData,
}: {
  findPageData: TFindPageData;
}) {
  const t = await getTranslations("letter");
  const {
    senders,
    recipients,
    writing_lieu,
    writing_lieu_approx,
    writing_date,
    writing_date_approx,
    writing_heure,
    writing_heure_approx,
    edition,
    storage_place,
    storage_call_number,
    source_url,
    letter_images,
    transcription,
    description,
    last_published_at,
  } = await djangoFetchData<TLetter>(findPageData.apiUrl, {}, [
    `senders(person(${INDIVIDU_FIELDS}))`,
    `recipients(person(${INDIVIDU_FIELDS}))`,
    `writing_lieu(${PLACE_FIELDS})`,
    `storage_place(${PLACE_FIELDS})`,
    "letter_images(-thumbnail)",
    "-transcription_text",
  ]);
  const metadataRows = [
    {
      key: "edition",
      label: t("printed"),
      value: <RichText value={edition} />,
    },
    {
      key: "storage",
      label: t("storagePlace"),
      value:
        storage_place === null ? null : (
          <DividedStack
            direction="row"
            spacing={1}
            useFlexGap
            dividerProps={{
              orientation: "vertical",
              flexItem: true,
              variant: "middle",
            }}
            sx={{ alignItems: "baseline", flexWrap: "wrap" }}
          >
            <Box sx={{ maxWidth: "100%" }}>
              <PlaceChip {...storage_place} />
            </Box>
            {storage_call_number ? <span>{storage_call_number}</span> : null}
          </DividedStack>
        ),
    },
    {
      key: "source_url",
      label: t("sourceUrl"),
      value:
        source_url === "" ? null : (
          <OurLink href={source_url}>{source_url}</OurLink>
        ),
    },
    {
      key: "publication",
      label: t("publication"),
      value: (
        <DividedStack
          direction="row"
          spacing={1}
          dividerProps={{ orientation: "vertical", flexItem: true }}
          sx={{ alignItems: "stretch", justifyContent: "stretch" }}
        >
          <UserLink user={findPageData.owner} />
          <SpaceTime date={findPageData.firstPublishedAt} hideIcon />
          {last_published_at !== findPageData.firstPublishedAt ? (
            <Stack direction="row" spacing={0.5}>
              <span>{t("modifiedOn")}</span>
              <SpaceTime date={last_published_at} hideIcon />
            </Stack>
          ) : null}
        </DividedStack>
      ),
    },
  ];
  return (
    <Grid
      container
      spacing={4}
      sx={{ flexDirection: "column", flexWrap: "nowrap" }}
    >
      <Grid container spacing={4}>
        <Grid
          size={{ xs: 12, md: 6, lg: 5 }}
          sx={{
            display:
              letter_images.length === 0
                ? { xs: "none", md: "block" }
                : undefined,
          }}
        >
          <Paper
            sx={{
              position: "sticky",
              top: 20,
              borderTopLeftRadius: 0,
              borderBottomLeftRadius: 0,
              overflow: "hidden",
            }}
          >
            <LetterImagesReader letterImages={letter_images} />
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, md: 6, lg: 7 }}>
          <Paper
            sx={{
              py: 2,
              borderTopRightRadius: 0,
              borderBottomRightRadius: 0,
            }}
          >
            <Container>
              <DividedStack spacing={1}>
                <Stack
                  direction="row"
                  spacing={2}
                  useFlexGap
                  sx={{ justifyContent: "space-between", flexWrap: "wrap" }}
                >
                  <Stack
                    direction="row"
                    spacing={1}
                    useFlexGap
                    sx={{
                      flexWrap: "wrap",
                      alignItems: "center",
                      maxWidth: "100%",
                    }}
                  >
                    <Typography color="textDisabled">{t("from")}</Typography>
                    {senders.map(({ person }) => (
                      <PersonChip key={person.id} {...person} />
                    ))}
                    {recipients.length === 0 ? null : (
                      <>
                        <Typography color="textDisabled">{t("to")}</Typography>
                        {recipients.map(({ person }) => (
                          <PersonChip key={person.id} {...person} />
                        ))}
                      </>
                    )}
                  </Stack>
                  <SpaceTime
                    place={writing_lieu}
                    fuzzyPlace={writing_lieu_approx}
                    date={writing_date}
                    fuzzyDate={writing_date_approx}
                    time={writing_heure}
                    fuzzyTime={writing_heure_approx}
                    chip
                  />
                </Stack>
                {transcription.trim() ? (
                  <RichText value={transcription} />
                ) : (
                  <Empty>{t("missingTranscription")}</Empty>
                )}
                {getFilteredRows(metadataRows).length === 0 ? null : (
                  <Metadata rows={metadataRows} />
                )}
              </DividedStack>
            </Container>
          </Paper>
        </Grid>
      </Grid>
      {description ? (
        <Grid>
          <Container>
            <Paper sx={{ p: 2 }}>
              <Typography variant="overline">{t("description")}</Typography>
              <RichText value={description} />
            </Paper>
          </Container>
        </Grid>
      ) : null}
      <Grid>
        <Container>
          <Citation findPageData={findPageData} showParent showPublicationDate />
        </Container>
      </Grid>
    </Grid>
  );
}
