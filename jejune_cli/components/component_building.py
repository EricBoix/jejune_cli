"""Explicit component wiring — called by AppContext.__init__."""

from __future__ import annotations

from jejune_cli.core.component_registry import ComponentRegistry
from jejune_cli.core.containerized_context import ContainerizedContext
from jejune_cli.components.ext.component_ext_command_docker import CompCommandDocker
from jejune_cli.components.ext.component_ext_network import CompNetwork
from jejune_cli.components.ext.component_ext_command_git import CompCommandGit
from jejune_cli.components.ext.component_ext_server_docker_daemon import (
    CompServerDockerDaemon,
)
from jejune_cli.components.ext.component_ext_command_uv import CompCommandUv
from jejune_cli.components.ext.component_ext_server_pypi import CompServerPypi
from jejune_cli.components.ext.component_ext_server_docker_hub import (
    CompServerDockerHub,
)
from jejune_cli.components.ext.component_ext_server_git import CompServerGit
from jejune_cli.components.ext.component_ext_server_llm import CompServerLlm
from jejune_cli.components.ext.component_ext_server_llm_observability import (
    CompServerLlmObservability,
)
from jejune_cli.plugins.component_ext_plugin_packages import CompPluginPackages
from jejune_cli.components.component_ecosystem import CompEcosystem
from jejune_cli.components.component_git_access import CompGitAccess
from jejune_cli.components.catalog.component_catalog import CompCatalog
from jejune_cli.components.component_manifest import CompManifest
from jejune_cli.components.component_rule import CompRule
from jejune_cli.components.containers.component_cont_convert import CompConvert
from jejune_cli.components.containers.component_cont_converters import CompConverters
from jejune_cli.components.containers.component_cont_neo4j import CompNeo4j
from jejune_cli.components.containers.component_cont_oxigraph import CompOxigraph
from jejune_cli.components.containers.component_cont_graph import CompGraph
from jejune_cli.components.containers.component_cont_neo4j_to_rdf_ttl import (
    CompNeo4jToRdfTtl,
)
from jejune_cli.components.component_deployment import CompDeployment
from jejune_cli.core.containers_cross_process_coordination import ContainerCoordination
from jejune_cli.plugins.plugin_package_catalog import PluginPackageCatalog
from jejune_cli.plugins.plugin_registry import PluginRegistry
from jejune_cli.roles.role_registry import RoleRegistry


def build_components(
    registry: ComponentRegistry,
    coordination: ContainerCoordination,
    role_registry: RoleRegistry,
    plugin_registry: PluginRegistry,
) -> ContainerizedContext:
    """Instantiate all built-in components with explicit dependencies and register them."""
    catalog = PluginPackageCatalog(registry, role_registry, plugin_registry)

    # Ext command components
    docker_command = CompCommandDocker()
    git_command = CompCommandGit()
    uv_command = CompCommandUv()

    # Ext components with no upstream deps
    docker_daemon = CompServerDockerDaemon()
    network = CompNetwork()

    # Ext server components that depend on network
    pypi_server = CompServerPypi(network=network)
    docker_hub = CompServerDockerHub(
        network=network, docker_command=docker_command, docker_daemon=docker_daemon
    )
    git_server = CompServerGit(network=network, git_command=git_command)
    llm = CompServerLlm(network=network)

    git_access = CompGitAccess(git_command=git_command)

    # Higher-level ext components
    ecosystem = CompEcosystem(
        git_server=git_server,
        git_access=git_access,
        role_registry=role_registry,
        plugin_registry=plugin_registry,
    )
    catalog_comp = CompCatalog(
        ecosystem=ecosystem,
        git_access=git_access,
        role_registry=role_registry,
        plugin_registry=plugin_registry,
    )
    manifest = CompManifest()
    plugin_packages = CompPluginPackages(
        git_server=git_server, uv_command=uv_command, catalog=catalog
    )

    # Register runtime dependencies (policy providers, excluded from topology)
    network.set_runtime_dependency("ecosystem", ecosystem)
    git_command.set_runtime_dependency("ecosystem", ecosystem)

    # Bundle shared infrastructure; handed to plugins by AppContext via PluginRegistry
    context = ContainerizedContext(
        docker=docker_command,
        docker_daemon=docker_daemon,
        coordination=coordination,
        git_server=git_server,
        plugin_packages=plugin_packages,
        ecosystem=ecosystem,
        git_access=git_access,
        role_registry=role_registry,
    )

    # Cont components
    llm_obs = CompServerLlmObservability(context=context)
    neo4j = CompNeo4j(git_server=git_server, docker_hub=docker_hub, context=context)
    oxigraph = CompOxigraph(context=context)
    graph = CompGraph(
        git_server=git_server,
        neo4j=neo4j,
        llm=llm,
        llm_observability=llm_obs,
        context=context,
    )
    convert = CompConvert(
        pypi_server=pypi_server,
        git_access=git_access,
        ecosystem=ecosystem,
        context=context,
    )
    rule = CompRule(convert=convert)
    converters_comp = CompConverters(
        docker_daemon=docker_daemon,
        ecosystem=ecosystem,
        catalog_comp=catalog_comp,
        context=context,
    )
    neo4j_to_rdf_ttl = CompNeo4jToRdfTtl(
        git_server=git_server, docker_hub=docker_hub, context=context
    )
    # The sources of these images are repositories of the ecosystem (listed by
    # `ecosystem status`, and the ones `images` compares the commits recorded in
    # the images to)
    ecosystem.register_repository(graph.name, "jejune_extract_knowledge_graph")
    ecosystem.register_repository(neo4j_to_rdf_ttl.name, "jejune_neo4j_to_rdf_ttl")
    deployment = CompDeployment(
        network=network,
        catalog_comp=catalog_comp,
        docker_daemon=docker_daemon,
        docker_command=docker_command,
        plugin_registry=plugin_registry,
        ecosystem=ecosystem,
        git_access=git_access,
    )

    # Hosts that git-server asserts reachable: catalog entries, Dockerfile clones
    git_server.add_url_source(catalog_comp)
    git_server.add_url_source(convert)

    for comp in [
        network,
        git_command,
        docker_command,
        docker_daemon,
        uv_command,
        pypi_server,
        docker_hub,
        git_server,
        git_access,
        llm,
        llm_obs,
        plugin_packages,
        ecosystem,
        catalog_comp,
        manifest,
        convert,
        rule,
        converters_comp,
        neo4j,
        oxigraph,
        graph,
        neo4j_to_rdf_ttl,
        deployment,
    ]:
        registry.add(comp)

    registry.validate()
    return context
